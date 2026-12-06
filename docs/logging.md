# Логирование backend

[← Глобальный каталог](./README.md)

Настройку читает `load_config` из process environment, а `bootstrap` применяет
её к logger namespace `smeshariki_ai`. Модуль
[`observability.py`](../backend/src/smeshariki_ai/observability.py) форматирует
события и переносит контекст между асинхронными задачами. Логи идут в stdout
backend-контейнера. Штатный Uvicorn access log отключён: HTTP-события формирует
backend, чтобы не записывать полный URL с query string.

| Переменная | Допустимые значения | По умолчанию |
| --- | --- | --- |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |
| `LOG_FORMAT` | `human`, `json` | `human` |

Неверное значение останавливает запуск при проверке конфигурации. В Compose
значения задаются через локальный `docker/.env`; без него действуют defaults.

## Схема события

Каждая запись содержит `timestamp` в UTC (ISO 8601 с `Z`), `level`, `logger`,
`event` и поля `request_id`, `dialog_id`, `call_id`, `tool_call_id`. В JSON
неприменимые идентификаторы имеют значение `null`; в `human` они могут
опускаться. События начала и завершения операции связаны идентификатором.

Терминальные события HTTP, фонового запуска диалога, LLM и инструментов
содержат `started_at`, `duration_ms` и `outcome`. `timestamp` такой записи
обозначает момент завершения, `duration_ms` измеряется монотонными часами.
Для HTTP дополнительно доступны метод, шаблон маршрута и статус, для LLM —
имя модели, число сообщений и доступных инструментов.

`POST /api/v1/dialogs/{dialog_id}/messages` возвращает `X-Request-ID`.
Его значение сохраняется в логах фоновой задачи после ответа `202`. Отдельное
SSE-подключение имеет собственный `request_id`; связь событий конкретного
диалога выполняется по `dialog_id`. Один LLM-вызов получает `call_id`, а
вызов инструмента — `tool_call_id` из ответа модели. Идентификаторы служат
для поиска событий, а не для аутентификации.

`dialog.stream.publish_failed` и `dialog.stream.read_failed` отмечают сбои
доставки через Redis с `dialog_id`. `dialog.run.status_unavailable` означает,
что бэкенд не смог обновить состояние запуска в PostgreSQL. Ни одно из этих
событий не включает содержимое запроса, ответа или потокового фрагмента.

## События аутентификации

`smeshariki_ai.auth.service` пишет `auth.user.registered`,
`auth.login.succeeded`, `auth.login.rejected`, `auth.refresh.succeeded`,
`auth.refresh.rejected`, `auth.refresh.reuse_detected` (уровень `WARNING`,
`outcome=family_revoked`) и `auth.logout.completed`. Из пользовательских
данных записывается только `user_id`, когда он известен. Логины, пароли,
хеши, токены, `jti`, cookie и тела запросов в журнал не попадают; отказ из-за
недоступного PostgreSQL или Redis виден как `http.request.failed` со статусом
`503`.

## События RAG

`smeshariki_ai.rag.lookup` пишет `rag.lookup.completed` на каждый вызов
инструмента `lookup_knowledge`: `outcome` (`found`, `not_found`,
`unavailable`), `match_count`, `suggestion_count`, `started_at` и
`duration_ms`. При ошибке хранилища событие имеет уровень `WARNING` и
`error_type`, при отсутствии загруженных знаний — `reason=not_loaded`. Текст
запроса, подсказки и знания в журнал не попадают
([страница RAG](./rag.md#инструмент-lookup_knowledge)).

BM25 пишет `lore.search.completed` с `outcome`, `match_count`, `hit_count`,
`query_term_count`, `top_score`, `index_version`, `started_at` и
`duration_ms`. Инструмент `search_lore` добавляет `lore.tool.completed` с
`passage_count` и `context_chars`: по этим полям видно, сколько фрагментов
реально ушло в контекст. Текст запроса, фрагменты, заголовки документов и
идентификаторы чанков в журнал не попадают
([BM25-поиск](./lore.md#инструмент-search_lore)).

Обслуживание знаний пишет `rag.export.completed`, `rag.delete.completed`,
`rag.restore.completed` и `rag.load.completed` с `outcome`, `started_at`,
`duration_ms` и числовыми счётчиками `entity_count`, `deleted_count` или
`conflict_count`. При отказе есть `reason` или `error_type`; `id` сущностей,
номера ревизий, пути и содержимое знаний в журнал не попадают. Все
перечисленные поля входят в безопасный список
`observability._SAFE_FIELDS`.

## Метрики модели

`llm.request.completed` содержит длительность вызова, а при текстовом ответе
также `time_to_first_token_ms`. Поля `input_tokens`, `output_tokens` и
`total_tokens` записываются только если потоковый провайдер вернул корректный
usage. При отсутствии или некорректности метаданных указывается
`usage_available=false`; нулевые значения не подставляются. Длительность
включает ожидание потока и внутренние повторы SDK, если они есть. Отдельная
стоимость вызова не вычисляется.

Журнал содержит стабильные имена событий, типы ошибок и безопасные статусы.
Тексты запросов, ответов и исключений, аргументы инструментов и секреты
туда не передаются. Подробнее о требованиях и проверках — в
[SDD-спецификации](../specs/changes/backend-observability-logging/spec.md).
