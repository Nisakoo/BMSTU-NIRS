# Проверка Markdown в сказках

- REQ-001, REQ-006. Миграция 0020 → 0021 сохраняет текст и идентификаторы старой версии, присваивает ей `plain_text`. API новой версии отдаёт `markdown`, исходник и ссылку на базу. OpenAPI содержит `format`.
- REQ-002, REQ-004. Модульные тесты проверили инструкцию генерации, установку `markdown`, сохранение HTML как текста и ограничения размера. PostgreSQL проверил запись версии и откат ошибочного хода.
- REQ-003, REQ-005. Контракт в `docs/stories.md` описывает безопасное отображение и будущие браузерные проверки. Реализация читалки в эту поставку не входит.
- `uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application` — 150 passed.
- `make test-integration PYTEST_ARGS="backend/tests/integration/db/test_postgres_stories.py backend/tests/integration/db/test_postgres_history.py backend/tests/integration/api/test_dialog_history.py backend/tests/integration/api/test_dialog_runs.py backend/tests/integration/api/test_sse.py"` — 50 passed на PostgreSQL и Redis. Первый прогон обнаружил ошибку подготовки тестовых данных старой схемы, исправлена.
- `npm test -- tests/agent-api.test.js` в Node 22 — 29 passed. Ruff, проверка форматирования и `git diff --check` пройдены.
- Поведение конкретной LLM и браузерной читалки не проверялось. Модель и читалка получают согласованный контракт, тесты генерации используют fake.

## Проверка перед публикацией

- Операцию записи сообщения используют оба PostgreSQL-адаптера в общей транзакции. Проверка непустого Markdown сохраняет крайние пробелы и переносы.
- Модульные тесты агента, application, dialogs и bootstrap — 194 passed. Повторная проверка исходника Markdown — 4 passed.
- `make test-integration PYTEST_ARGS="backend/tests/integration/api backend/tests/integration/db backend/tests/integration/cache"` — 321 passed. Pydantic выдал предупреждение о типе LiteLLM.
