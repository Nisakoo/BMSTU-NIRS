# План Markdown в версиях сказок

[Согласованная спецификация](spec.md)

## Реализация

1. **Миграция и модель** (REQ-001, REQ-004). Добавить миграцию `0021` после `0020`: заполнить поле `format` существующих версий значением `plain_text`, ограничить значения `plain_text` и `markdown`, сохранить текст и идентификаторы. В `stories/models.py` ввести тип формата для черновика и сохранённой версии. В `db/stories.py` записывать формат в той же транзакции, что версию и сообщение, и читать его вместе с текстом.
2. **Генерация** (REQ-002, REQ-004, REQ-006). В `agent/runtime.py` и `application/story_generation.py` запросить разрешённый Markdown в инструкции генерации и явно присваивать генерируемым черновикам `markdown`. Сохранить существующую проверку непустого текста и ограничения размера. Не разбирать и не преобразовывать исходник, включая HTML-фрагменты, ссылки и изображения.
3. **API и контракт** (REQ-001, REQ-003, REQ-005, REQ-006). Через существующую модель `StoryVersion` отдавать `format` в `GET /api/v1/stories/{story_id}/versions/{version_id}` и OpenAPI. Метаданные карточек и SSE сохраняют существующую форму. Обновить `docs/stories.md` и `docs/database.md`, включая правила безопасного рендеринга из спецификации и браузерные проверки при будущей реализации читалки.

## Проверки

- Добавить в существующие тесты runtime проверку инструкции генерации и валидации пустого и слишком длинного текста. Проверить, что сырой HTML и опасные URL остаются в исходнике, а формат выставляется по режиму генерации.
- В `backend/tests/integration/db/test_postgres_stories.py` проверить миграцию с `0020` на `0021` на существующей сказке, включая дословное сохранение текста и ссылки. Проверить новую версию с Markdown и HTML-фрагментом через сохранение, чтение HTTP и OpenAPI, правку старой версии, атомарность и проверку владельца. Использовать реальные PostgreSQL и Redis.
- Запустить затронутые существующие тесты генерации, диалогов, SSE и фронтенд-клиента, поскольку API выдаёт дополнительное поле. Проверить линтер, форматирование и итоговый diff.

```sh
uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application
make test-integration PYTEST_ARGS="backend/tests/integration/db/test_postgres_stories.py backend/tests/integration/db/test_postgres_history.py backend/tests/integration/api/test_dialog_history.py backend/tests/integration/api/test_dialog_runs.py backend/tests/integration/api/test_sse.py"
npm --prefix frontend test -- tests/agent-api.test.js
uv run --project backend --locked ruff check backend
uv run --project backend --locked ruff format --check backend
git diff --check
```

На Verify сопоставить результаты с REQ-001–REQ-006 и указать, что браузерные проверки читалки выполняются при её реализации.
