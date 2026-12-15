# База данных

[← Глобальный каталог](./README.md)

Backend хранит постоянные данные в PostgreSQL 17. База — инфраструктурная
зависимость backend: она работает в отдельном Compose-контейнере `postgres`, но
подключение, схема и миграции принадлежат пакету `smeshariki_ai.db`.

Схема включает таблицы аутентификации (миграция `0001`), постоянную историю
диалогов пользователя (миграция `0002`), знания RAG (миграции `0003`,
`0004`, `0010`–`0012`, `0016`), BM25-индекс лора (миграция `0015`) и озвучку
(миграции `0013`, `0014`, `0018`, `0023`).

| Таблица | Назначение | Состояние |
| --- | --- | --- |
| `users` | Учётные записи и роли | Реализовано, миграция `0001` |
| `refresh_sessions` | Refresh-токены и их ротация | Реализовано, миграция `0001` |
| `dialogs` | Диалоги пользователя | Реализовано, миграции `0002`, `0007` |
| `messages` | Сообщения диалога | Реализовано, миграция `0002` |
| `dialog_runs` | Статус генерации и ссылка на готовый ответ | Миграция `0019` |
| `rag_*` | Структурированные знания RAG и журнал операций: схема описана в [модели знаний](./knowledge.md#физическая-схема) | Реализовано, миграции `0003`, `0004`, `0010`–`0012`, `0016` |
| `rag_lore_*` | Документы, чанки, postings, статистика и журнал BM25-поиска по лору: схема описана в [BM25-поиске](./lore.md#хранение-и-масштаб) | Реализовано, миграция `0015` |
| `message_feedback` | Оценки ответов ассистента (1–5) | Реализовано, миграции `0005`, `0006` |
| `message_reports` | Жалобы на ответы ассистента | Реализовано, миграции `0008`, `0009` |
| `message_audio` | Метаданные озвучки по сообщению и голосу; MP3 — в Ceph | Реализовано, миграции `0013`, `0014` |
| `story_version_audio` | Озвучка версии сказки для выбранного голоса | Реализовано, миграция `0023` |
| `audio_object_deletions` | Очередь удаления MP3 из Ceph | Реализовано, миграция `0018` |

Миграция `0010` добавляет в `rag_loads` колонку `operation` (`load` или
`delete`), миграция `0011` — значение `restore`, миграция `0012` включает
`pg_trgm` и GIN-индексы для подсказок имён. Таблица остаётся журналом операций
знаний: загрузка, удаление и восстановление пишут в неё начало, конец,
длительность, число сущностей и счётчики по типам. Ревизии `rag_revisions`
различают `create`, `update` и `delete`.

## Где находится реализация

- [`db/tables.py`](../backend/src/smeshariki_ai/db/tables.py) — описание
  таблиц в SQLAlchemy Core;
- [`db/stores.py`](../backend/src/smeshariki_ai/db/stores.py) —
  `PostgresUserStore` и `PostgresRefreshSessionStore`;
- [`db/history.py`](../backend/src/smeshariki_ai/db/history.py) —
  `PostgresHistoryStore` (контракт `HistoryStore` из [диалогов](./dialogs.md));
- [`db/reports.py`](../backend/src/smeshariki_ai/db/reports.py) —
  `PostgresReportStore` (контракт `ReportStore` из [панели администратора](./admin.md));
- [`db/engine.py`](../backend/src/smeshariki_ai/db/engine.py) — ленивый async
  engine (`asyncpg`);
- [`db/migrations/`](../backend/src/smeshariki_ai/db/migrations/) — Alembic
  environment и версии миграций;
- [`db/migrate.py`](../backend/src/smeshariki_ai/db/migrate.py) — команда
  применения миграций.

## Схема

```mermaid
erDiagram
    users ||--o{ refresh_sessions : "владеет"
    users ||--o{ dialogs : "владеет"
    dialogs ||--o{ messages : "содержит"
    dialogs ||--o{ dialog_runs : "запускает"
    messages |o--o{ dialog_runs : "готовый ответ"
    messages ||--o{ message_audio : "озвучивается"
    story_versions ||--o{ story_version_audio : "озвучивается"
    refresh_sessions |o--o| refresh_sessions : "replaced_by"

    users {
        uuid id PK
        text login "3-32 [A-Za-z0-9_.-]"
        text password_hash "argon2id PHC"
        text role "user | admin"
        timestamptz created_at
        timestamptz updated_at
    }
    refresh_sessions {
        uuid id PK "= sid в access JWT"
        uuid user_id FK
        uuid family_id
        bytea token_hash UK "SHA-256"
        timestamptz created_at
        timestamptz expires_at
        timestamptz revoked_at "NULL = активна"
        uuid replaced_by FK
    }
    dialogs {
        uuid id PK "совместим с текущим dialog_id"
        uuid user_id FK
        text title "NULL"
        timestamptz created_at
        timestamptz updated_at
    }
    messages {
        bigint id PK "identity"
        uuid dialog_id FK
        int position
        text role "user | assistant"
        text content
        timestamptz created_at
    }
    dialog_runs {
        uuid dialog_id PK,FK
        uuid run_id PK
        text status
        bigint message_id FK "NULL до завершения"
    }
```

### `users`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `id` | `uuid` | PK; UUIDv4 генерирует приложение |
| `login` | `text` | `NOT NULL`, `CHECK login ~ '^[A-Za-z0-9_.-]{3,32}$'` |
| `password_hash` | `text` | `NOT NULL`, строка argon2id в формате PHC |
| `role` | `text` | `NOT NULL DEFAULT 'user'`, `CHECK role IN ('user','admin')` |
| `created_at`, `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

Индекс `users_login_lower_key` — `UNIQUE (lower(login))`: логин хранится в
исходном регистре, а уникальность и поиск выполняются без учёта регистра.

### `refresh_sessions`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `id` | `uuid` | PK; передаётся в access JWT как `sid` |
| `user_id` | `uuid` | `NOT NULL`, FK `users(id) ON DELETE CASCADE`, индекс |
| `family_id` | `uuid` | `NOT NULL`, индекс; общий для цепочки ротаций одного входа |
| `token_hash` | `bytea` | `NOT NULL UNIQUE`; SHA-256 от refresh-токена |
| `created_at`, `expires_at` | `timestamptz` | `NOT NULL` |
| `revoked_at` | `timestamptz` | `NULL` — сессия активна |
| `replaced_by` | `uuid` | FK `refresh_sessions(id) ON DELETE SET NULL` |

Ротация выполняется одной транзакцией: вставка новой сессии и условный
`UPDATE ... WHERE revoked_at IS NULL` старой. Если старая уже отозвана
параллельным запросом, транзакция откатывается и сервис считает это повторным
использованием токена. Сам refresh-токен в базе не хранится.

### `dialogs`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `id` | `uuid` | PK; тот же UUID, что сейчас возвращает `POST /api/v1/dialogs` |
| `user_id` | `uuid` | `NOT NULL`, FK `users(id) ON DELETE CASCADE` |
| `title` | `text` | `NULL` |
| `created_at`, `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

Индекс `dialogs_user_id_updated_at_idx` — `(user_id, updated_at DESC)` для
списка диалогов пользователя от новых к старым. `title` задаётся из первого
запроса при первом сохранении сообщений (в одну строку, целиком до 200
символов) и затем не меняется; миграция `0007` пересчитала из первого
запроса названия, обрезанные прежним лимитом в 60 символов; `updated_at`
обновляется при каждом добавлении сообщений.

### `messages`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `id` | `bigint` | PK, `GENERATED ALWAYS AS IDENTITY` |
| `dialog_id` | `uuid` | `NOT NULL`, FK `dialogs(id) ON DELETE CASCADE` |
| `position` | `int` | `NOT NULL`, `UNIQUE (dialog_id, position)` |
| `role` | `text` | `NOT NULL`, `CHECK role IN ('user','assistant')` |
| `content` | `text` | `NOT NULL` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

`position` задаёт порядок и делает атомарное добавление пары «пользователь —
ассистент» проверяемым на конфликт (`messages_dialog_id_position_key`).
Добавление выполняется одной транзакцией: `SELECT ... FOR UPDATE` строки
диалога сериализует параллельные добавления, новые позиции продолжают
максимальную, а `updated_at` и `title` диалога обновляются в той же
транзакции. Tool calls и tool results не хранятся.

### `dialog_runs`

Первичный ключ — `(dialog_id, run_id)`. `dialog_id` ссылается на `dialogs(id)`
с каскадным удалением. Статус принимает значения `queued`, `running`,
`completed`, `failed` и `interrupted`. Ненулевой `message_id` обязателен
только при `completed`. Он ссылается на сохранённый ответ ассистента в
`messages(id)`. `completed` записывается в транзакции с парой сообщений.
При старте бэкенд с одним процессом меняет оставшиеся открытые запуски на
`interrupted`. Промежуточные фрагменты хранятся в Redis Streams.

### `message_feedback`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `message_id` | `bigint` | PK, FK `messages(id) ON DELETE CASCADE` |
| `score` | `smallint` | `NOT NULL`, `CHECK score BETWEEN 1 AND 5` |
| `created_at`, `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

Балл 1–5 соответствует мордашкам от грустного Ёжика до Кроша в восторге.
Миграция `0006` заменила столбец `value` (`like`/`dislike`) на `score`,
перенеся `like` → 5 и `dislike` → 1; её downgrade возвращает `value`
(3–5 → `like`, 1–2 → `dislike`). Оценка одна на ответ: её ставит владелец диалога, повторная оценка
заменяет прежнюю (`INSERT ... ON CONFLICT DO UPDATE`), снятие удаляет строку.
Перед записью хранилище проверяет, что сообщение — ответ ассистента в
диалоге этого пользователя. Удаление пользователя каскадно удаляет и оценки.

### `message_audio`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `message_id` | `bigint` | часть PK, FK `messages(id) ON DELETE CASCADE` |
| `voice_id` | `text` | часть PK, встроенный голос Silero |
| `status` | `text` | `NOT NULL`, `CHECK status IN ('pending','ready','failed')` |
| `text_hash` | `text` | `NOT NULL`, SHA-256 исходного текста ответа |
| `voice_version` | `text` | `NOT NULL`, модель/голос/скорость/версия нормализации |
| `object_key` | `text` | nullable, ключ MP3 в Ceph |
| `size_bytes` | `int` | nullable, `>= 0` |
| `etag` | `text` | nullable, ETag Ceph |
| `mime_type` | `text` | nullable; `audio/mpeg` для готового аудио |
| `duration_ms` | `int` | nullable, `>= 0` |
| `audio_data` | `bytea` | legacy-поле для ленивого переноса в Ceph, новые записи его не пишут |
| `error_code` | `text` | nullable |
| `created_at`, `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

Одна строка на пару `(message_id, voice_id)`. `object_key` указывает на
приватный объект Ceph; при повторной генерации старый ключ сохраняется до
успешной замены. `pending` без объекта означает генерацию, `pending` с
существующим `object_key` после рестарта снова считается `ready`. Колонка
`audio_data` нужна только для переноса старых строк и после backfill пуста.
Контракт, ключи объектов и API описаны в [озвучке](./audio.md).

### `story_version_audio`

Миграция `0023` вводит ключ `(version_id, voice_id)`. Поле `version_id`
имеет тип UUID и ссылается на `story_versions.id` с `ON DELETE CASCADE`.
Статус, хеш текста, версия голоса и сведения о файле соответствуют
`message_audio`. Поля `audio_data` нет. Удаление сообщения и диалога
не влияет на записи версии. [Решение о хранении](./adr/008-story-version-audio.md).

### `audio_object_deletions`

`object_key` — первичный ключ задачи, `retry_after` — время, начиная с
которого задачу можно обработать. Индекс по `retry_after, object_key`
поддерживает выборку готовых задач. Триггеры удаления `message_audio` и `story_version_audio` сохраняют
ключ в той же транзакции, включая каскадное удаление диалога или сказки.
У очереди нет внешних ключей к этим таблицам, поэтому задания переживают удаление метаданных.

### `message_reports`

| Столбец | Тип | Ограничения |
| --- | --- | --- |
| `id` | `bigint` | PK, `GENERATED ALWAYS AS IDENTITY` |
| `message_id` | `bigint` | `UNIQUE`, FK `messages(id) ON DELETE SET NULL`, nullable |
| `user_id` | `uuid` | `NOT NULL`, FK `users(id) ON DELETE CASCADE` |
| `reason` | `text` | `NOT NULL`, `CHECK reason IN ('scary','rude','wrong','other')` |
| `comment` | `text` | nullable, `CHECK char_length(comment) <= 500` |
| `request_text` | `text` | nullable: копия запроса пользователя перед ответом |
| `answer_text` | `text` | `NOT NULL`: копия ответа |
| `status` | `text` | `NOT NULL DEFAULT 'new'`, `CHECK status IN ('new','resolved','dismissed')` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` |
| `resolved_at` | `timestamptz` | nullable |
| `resolved_by` | `uuid` | FK `users(id) ON DELETE SET NULL`, nullable |
| `seen_at` | `timestamptz` | nullable: когда пользователь закрыл новость о разборе (миграция `0009`) |

Индекс `ix_message_reports_status_created_at (status, created_at DESC)` служит
списку жалоб администратора. Тексты копируются при подаче
(`INSERT ... SELECT`), поэтому удаление диалога пользователем лишь обнуляет
`message_id`. Повторная жалоба на тот же ответ не вставляет строку
(`ON CONFLICT (message_id) DO NOTHING`) и даёт `ReportExistsError`. Закрытие
жалобы записывает `resolved_at` и `resolved_by`, возврат в `new` обнуляет их
и `seen_at`. Новости пользователя — его жалобы со статусом не `new` и
`seen_at IS NULL`; название истории берётся через `messages` → `dialogs`.

## Голос персонажа

Миграция `0016` добавляет в `rag_character_versions` поля `interests`,
`voice_story_role`, `voice_examples` и `voice_never_says`, а также таблицу
`rag_character_dynamics` с устойчивыми моделями взаимодействия. Таблица
ссылается на версию персонажа каскадом и на второго персонажа через
`RESTRICT`; `sources` хранится как JSONB. Полный канон по-прежнему содержит
интересы и предметы, а `story-canon` отдаёт только голос и черты характера.

## BM25-индекс лора

Миграция `0015` добавляет отдельное семейство `rag_lore_*`; оно не связано
внешними ключами с другими модулями и описано в
[BM25-поиске по лору](./lore.md#хранение-и-масштаб).

| Таблица | Назначение |
| --- | --- |
| `rag_lore_documents` | Документы лора: `id`, `title`, `text`, `source`, `continuity`, `characters`, `tags` |
| `rag_lore_chunks` | Чанки: `document_id`, `position`, `text`, `term_count` |
| `rag_lore_terms` | Термы и число чанков с термом (`df`) |
| `rag_lore_postings` | Инвертированный индекс: `term`, `chunk_id`, `tf` |
| `rag_lore_stats` | Синглтон: `n_chunks`, `avgdl`, версия корпуса |
| `rag_lore_loads` | Журнал полных замен корпуса |

`lore-load` заменяет корпус в одной транзакции под advisory lock; postings и
статистика пересчитываются, журнал загрузок сохраняется. Поиск считает BM25 в
PostgreSQL и не загружает корпус в память backend.

## Решения

- `role` — `text` с `CHECK`, а не PostgreSQL enum: новая роль добавляется
  миграцией ограничения без `ALTER TYPE`.
- UUID генерирует приложение, поэтому идентификаторы известны до вставки и
  совпадают с уже опубликованным форматом API.
- Удаление пользователя каскадно удаляет его refresh-сессии, диалоги и
  сообщения.
- Ошибки подключения и SQL адаптеры аутентификации превращают в
  `AuthUnavailableError`, адаптер истории — в `DialogStoreUnavailableError`;
  engine создаётся с `hide_parameters=True`, чтобы хеши не попадали в текст
  исключений.

## Миграции

Миграции — Alembic-скрипты в пакете backend, источник истины для схемы.
`tables.py` повторяет их для запросов и должен меняться вместе с ними.

```sh
# В Compose: одноразовый сервис migrate выполняет перед стартом backend
python -m smeshariki_ai.db.migrate
# Вручную из корня репозитория (поднимает postgres при необходимости)
make migrate
```

Команда берёт `DATABASE_URL` через `load_config`, поэтому ей нужен тот же
environment, что и backend; Compose передаёт его общим YAML-якорем. Отдельный
`alembic.ini` не используется: `script_location` и engine задаются в
`migrate.py`. Новая версия добавляется файлом в `db/migrations/versions/`
со следующим номером ревизии.

## SDD-артефакты

- [спецификация](../specs/changes/backend-auth-jwt/spec.md);
- [спецификация постоянной истории](../specs/changes/user-dialog-history/spec.md),
  [план](../specs/changes/user-dialog-history/plan.md);
- [план](../specs/changes/backend-auth-jwt/plan.md),
  [результат проверки](../specs/changes/backend-auth-jwt/verification.md);
- постоянная история диалогов: [спецификация](../specs/changes/dialog-history/spec.md),
  [план](../specs/changes/dialog-history/plan.md);
- BM25-индекс лора: [спецификация](../specs/changes/lore-bm25-core/spec.md),
  [план](../specs/changes/lore-bm25-core/plan.md).

## Артефакты сказок

Миграция 0020 добавляет `stories`, неизменяемые `story_versions`, `story_pins`,
связи с сообщениями `story_message_versions` и сохранённые уточнения
`story_clarifications`. Номер версии уникален внутри сказки. Базовая версия
и версия на полке принадлежат той же сказке. Удаление чата удаляет связи с его
сообщениями и уточнения, а истории сказок принадлежат владельцу.

Миграция 0021 добавляет формат версии сказки. Существующие записи получают
`plain_text`; новые сгенерированные версии сохраняются как `markdown`.

Миграция 0022 добавляет `pinned_at` в `story_pins` для сортировки полки по
времени закрепления версии.
