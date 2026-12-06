# Проверка артефактов сказок

- REQ-001–REQ-003. Модульные тесты агента проверили выбор действия через tool call и обычные текстовые дельты. Сквозной тест проверил создание двух самостоятельных сказок и правку конкретной старой версии через API.
- REQ-004. Уточнение восстановлено после пересоздания сервиса. Недопустимый вариант дал 404, повторный выбор сохранил ровно одну версию.
- REQ-005–REQ-006. PostgreSQL подтвердил откат хода при недоступной базе правки и конкурентную запись двух версий с общей базой и уникальными номерами. SSE ссылается на сохранённые версии.
- REQ-007–REQ-009. API и PostgreSQL проверили полку с точной версией, удаление чата и отдельное удаление сказки. Чужие версии и уточнения вернули 404, включая проверку роли администратора.
- REQ-010. Прошли существующие регрессии HTTP и SSE, OpenAPI проверен на поля ссылки и уточнения. Контракт опубликован в [docs/stories.md](../../../docs/stories.md).

## Команды

- `uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application backend/tests/unit/dialogs backend/tests/unit/test_bootstrap.py` — 187 passed.
- `make test-integration PYTEST_ARGS="backend/tests/integration/api backend/tests/integration/db/test_postgres_history.py backend/tests/integration/db/test_postgres_stories.py"` — 278 passed на временных PostgreSQL и Redis.
- `npm test -- tests/agent-api.test.js` в контейнере Node 22 — 29 passed для существующего HTTP/SSE-клиента.
- `uv run --project backend --locked ruff check backend`, `ruff format --check backend` и `git diff --check` — пройдены.

Генерация и выбор намерения проверены с детерминированными заменами LLM. Качество ответов конкретной подключённой модели отдельно не замерялось.

## Сведение с main 2c06aaa

- PostgreSQL-миграция артефактов перенесена на 0020 после 0019. Сообщение, версия и завершённый статус запуска сохраняются в общей транзакции.
- Модульные тесты агента, application, dialogs и bootstrap — 190 passed. Сериализация карточки и уточнения через тип события Redis и вывод SSE проверены отдельно.
- `make test-integration PYTEST_ARGS="-p no:cacheprovider backend/tests/integration/api backend/tests/integration/cache/test_redis_dialog_streams.py backend/tests/integration/db/test_postgres_history.py backend/tests/integration/db/test_postgres_stories.py backend/tests/integration/db/test_postgres_audio.py"` — 294 passed. Pydantic выдал предупреждение о типе LiteLLM.
- Ruff и `git diff --check` — пройдены.
