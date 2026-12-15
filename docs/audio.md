# Озвучка сказок

[← Глобальный каталог](./README.md)

Внизу читалки пользователь выбирает голос и нажимает «Озвучить».
Сервер берёт сохранённый текст открытой [версии сказки](./stories.md) без
отдельного заголовка. Короткая реплика агента остаётся в чате. Синтез
работает отдельно от генерации текста и не меняет сказку.

## Границы

- Синтез выполняется локально на CPU моделью Silero TTS v5 (`v5_ru`).
- API озвучки поддерживает встроенные голоса `aidar`, `baya`, `kseniya`, `xenia`, `eugene`. В читалке доступны Айдар (`aidar`) и Ксения (`xenia`).
- Выбор голоса хранится только во frontend в `localStorage`.
- Внешние TTS-сервисы не используются; модель не скачивается во время
  выполнения запроса.
- Текст берётся с сервера после проверки доступа к сказке и версии. При подготовке к чтению убираются маркеры Markdown.
- MP3 хранится в приватном Ceph bucket; прямой публичный URL не выдаётся.
- Готовая запись отдаётся владельцу сказки. Удаление исходного диалога сохраняет озвучку сказки.

## Где находится реализация

- [`speech/service.py`](../backend/src/smeshariki_ai/speech/service.py) —
  `NarratorSpeechService`;
- [`speech/silero.py`](../backend/src/smeshariki_ai/speech/silero.py) —
  CPU-адаптер Silero v5;
- [`speech/objects.py`](../backend/src/smeshariki_ai/speech/objects.py) —
  контракт `AudioObjectStore`;
- [`speech/ceph.py`](../backend/src/smeshariki_ai/speech/ceph.py) — S3-клиент
  Ceph RGW;
- [`speech/encoder.py`](../backend/src/smeshariki_ai/speech/encoder.py) —
  склейка WAV и MP3-кодирование через `ffmpeg`;
- [`speech/normalize.py`](../backend/src/smeshariki_ai/speech/normalize.py) —
  нормализация и нарезка текста;
- [`speech/store.py`](../backend/src/smeshariki_ai/speech/store.py) и
  [`db/audio.py`](../backend/src/smeshariki_ai/db/audio.py) — контракт и
  PostgreSQL-хранилище метаданных;
- [Маршруты версий](../backend/src/smeshariki_ai/api/stories.py) и [выдача MP3](../backend/src/smeshariki_ai/api/audio.py).
- [Маршруты сообщений](../backend/src/smeshariki_ai/api/app.py) остаются для совместимости.
- [`docker/fetch-silero.sh`](../docker/fetch-silero.sh) — загрузка модели;
- [Читалка](../frontend/src/widgets/story-reader/) показывает управление озвучкой из чата, библиотеки и с полки.
- [Модуль озвучки](../frontend/src/features/voiceover/) хранит выбор голоса и управляет плеером, опросом готовности и скачиванием MP3.

## Поток

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant Speech as NarratorSpeechService
    participant Provider as SileroSpeechProvider
    participant Ceph
    participant DB as story_version_audio
    participant Cleanup as Обработчик очереди удаления

    Browser->>API: POST /stories/{story}/versions/{version}/audio {"voice":"aidar"}
    API->>DB: Проверить владельца и прочитать версию
    API->>Speech: request_story(version, voice)
    Speech->>DB: start(version, voice, text_hash, voice_version)
    API-->>Browser: 202 {"status":"pending"}
    Speech->>Provider: synthesize chunks
    Provider-->>Speech: WAV chunks
    Speech->>Speech: join WAV + MP3 + duration
    Speech->>Ceph: PUT object
    Speech->>DB: complete(object_key, size, etag)
    Speech->>DB: поставить прежний объект в очередь удаления
    Cleanup->>Ceph: удалить прежний объект
    Browser->>API: GET /stories/{story}/versions/{version}/audio?voice=aidar
    API->>Ceph: GET object
    API-->>Browser: 200 audio/mpeg
```

Повторный `POST` обновляет готовую запись. Параллельные запросы одной пары версии и голоса используют общий активный синтез.
Старый MP3 остаётся доступным до успешного завершения новой генерации. Если
новая генерация завершилась ошибкой, старый объект и метаданные не меняются.

Синтез идёт в отдельном потоке; одновременных генераций не больше
`SPEECH_MAX_CONCURRENCY` (по умолчанию одна). Задачи отслеживаются и
отменяются при shutdown.

## Контракт API

Читалка работает с `/api/v1/stories/{story_id}/versions/{version_id}/audio`.
Доступ проверяется при каждом запросе, включая скачивание. Неизвестная версия,
чужая сказка и несовпадающая пара идентификаторов дают одинаковый `404`.

| Запрос | Результат |
| --- | --- |
| `POST` с `{"voice":"aidar"}` | `202 {"status":"pending"}` |
| `GET ?voice=aidar` | `200 audio/mpeg` при наличии MP3, `202` во время первого синтеза, `404` при отсутствии записи |
| `GET ?voice=aidar&poll=1` | Опрос после запуска. При повторном синтезе возвращает `202` до завершения и `503` при сбое, даже если для прослушивания доступен старый MP3. |
| `GET ?voice=aidar&download=1` | Загрузка файла `smeshariki-<version_id>-aidar.mp3` |

При чтении версии поле `audio_voices` содержит голоса с готовым MP3.
Если чтение метаданных аудио недоступно, список пуст и текст можно читать.
Превышение лимита текста и неверный голос дают `422`. Если озвучка выключена
или хранилище недоступно, аудиозапрос возвращает `503`.

### Существующий API сообщений

Чат больше не показывает элементы управления звуком. Сохранённые озвучки ответов
остаются привязанными к сообщениям. API сообщений читает текст ответа.

| Запрос | Ответ |
| --- | --- |
| `POST /api/v1/dialogs/{dialog_id}/messages/{message_id}/audio` с `{"voice":"aidar"}` | `202 {"status":"pending"}`; каждый запрос запускает новую генерацию |
| `GET /api/v1/dialogs/{dialog_id}/messages/{message_id}/audio?voice=aidar` | `202`, пока объекта нет; `200 audio/mpeg`, если есть готовый объект; `404` для чужого/неизвестного/пользовательского сообщения; `503` при ошибке Ceph или отключённой озвучке |
| `GET .../audio?voice=aidar&download=1` | тот же MP3 с `Content-Disposition: attachment; filename="smeshariki-<message_id>-aidar.mp3"` |

Без `voice` используется `SPEECH_VOICE`. Неизвестный голос даёт `422`.
`GET /api/v1/dialogs/{dialog_id}/messages` возвращает `audio_voices` — список
голосов, для которых в Ceph есть готовая запись.

## Хранение

Миграция `0023` добавляет `story_version_audio` с первичным ключом
`(version_id, voice_id)` и ссылкой на `story_versions.id`. У каждой версии
свои метаданные и файлы. Ключ в Ceph имеет вид
`smeshariki-audio/stories/{story_id}/{version_id}/{voice_id}/{generation_id}.mp3`.
При удалении сказки триггер ставит объекты всех её версий в очередь очистки
в той же транзакции. При откате сохраняются и метаданные, и MP3.

Для записей сообщений в Ceph используется прежний ключ.

```text
smeshariki-audio/{dialog_id}/{message_id}/{voice_id}/{generation_id}.mp3
```

`message_audio` (миграции `0013`, `0014`) хранит:

- `message_id`, `voice_id` — составной ключ;
- `status` — `pending`, `ready` или `failed`;
- `text_hash` — SHA-256 исходного текста;
- `voice_version` — модель, голос, скорость и версия нормализации;
- `object_key`, `size_bytes`, `etag`;
- `mime_type`, `duration_ms`, `error_code`;
- `created_at`, `updated_at`.

`audio_data` оставлен nullable для переноса старых записей в Ceph. Новые MP3
хранятся в Ceph. PostgreSQL ставит ключи MP3 в очередь `audio_object_deletions`
в той же транзакции, которая каскадно удаляет метаданные диалога. При откате
диалог сохраняет свои файлы. Сервер с включённой озвучкой обрабатывает очередь
и повторяет удаление при сбоях Ceph. Подтверждённые задания удаляются из очереди.

## Конфигурация

| Переменная | Значение по умолчанию | Назначение |
| --- | --- | --- |
| `SPEECH_ENABLED` | `true` в Python, `false` в Compose | Включает локальную озвучку |
| `SPEECH_VOICE` | `baya` | Голос, если клиент не передал `voice` |
| `SPEECH_SPEED` | `1.0` | Скорость речи, `0.5…2.0` |
| `SPEECH_MAX_CONCURRENCY` | `1` | Одновременных CPU-синтезов |
| `SPEECH_MAX_TEXT_CHARS` | `20000` | Максимальная длина текста для синтеза |
| `SPEECH_MODEL_PATH` | `/models/silero/v5_ru.pt` | Путь к модели |
| `CEPH_S3_ENDPOINT` | `http://ceph-rgw:7480` | S3 endpoint Ceph RGW |
| `CEPH_S3_BUCKET` | `smeshariki-audio` | Приватный bucket |
| `CEPH_S3_ACCESS_KEY` | `smeshariki` | Access key |
| `CEPH_S3_SECRET_KEY` | — | Secret key, только через env |
| `CEPH_S3_REGION` | `us-east-1` | Регион S3 |
| `CEPH_S3_PREFIX` | `smeshariki-audio` | Префикс ключей |

Модель не коммитится в Git. `docker/fetch-silero.sh` скачивает её по
официальному URL, проверяет SHA-256 и кладёт в
`docker/models/silero/v5_ru.pt`; Compose монтирует этот каталог read-only.
Задайте `SPEECH_ENABLED=true` и `CEPH_S3_SECRET_KEY` в `docker/.env`, затем
запустите `make run`. Сборка добавит зависимости озвучки, а Compose запустит
Ceph RGW и дождётся его готовности. При запуске Python на хосте укажите
`--extra speech` в `uv run --project backend --locked` и установите FFmpeg.

## Выбор голоса во frontend

- Выбор хранится в `localStorage` под ключом `smeshariki.voice`.
- Значение по умолчанию — `aidar`. Устаревший или неизвестный выбор при загрузке заменяется на `aidar`.
- Кнопка с именем рассказчика открывает список вверх.
- В меню доступны Айдар и Ксения, текущий голос отмечен галочкой.
- Выбор действует на все сказки в браузере и не меняет
  `SPEECH_VOICE` на backend.

Панель остаётся внизу читалки. При первом и повторном синтезе над ней
отображается «Готовим озвучку…». У готовой записи есть плеер с перемоткой,
скачиванием и повторной генерацией.
При закрытии читалки, смене версии или голоса старый плеер и опрос останавливаются.

## Ограничения

- Качество и скорость зависят от CPU и размера текста.
- Образ `s3gw` в Compose собран под `linux/amd64`; на Apple Silicon нужна
  эмуляция Docker.
- Модель Silero v5 распространяется по некоммерческой лицензии.
- Плеер не запускается автоматически.
- Ошибки синтеза и Ceph не раскрывают текст, аудио, ключи и исключения.

## Связанные SDD-артефакты

- [Первоначальная спецификация](../specs/changes/silero-narrator-tts/spec.md)
- [Выбор голоса и Ceph](../specs/changes/voice-selection-ceph/spec.md)
- [Озвучка версии в читалке](../specs/changes/story-reader-audio/spec.md)
- [План](../specs/changes/story-reader-audio/plan.md)
- [Результат проверки](../specs/changes/story-reader-audio/verification.md)
