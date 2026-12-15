# Проверка Skill Router

## Критерии

- REQ-001–002. Перехват LiteLLM в двух параллельных диалогах подтвердил одинаковую модель, температуру 0 и отсутствие инструментов при выборе. Основные вызовы до и после обращения к базе знаний используют исходную температуру. Проверены первый ход и выбор последней реплики.
- REQ-003–004. Тесты воспроизвели некорректный ответ и его преждевременную выдачу без роутера. После подключения неверный маршрут даёт только ошибку после старта, без записи сообщений и передачи текста. Классификация не повторяется после инструмента.
- REQ-005–006. Проверены разговор о версии, создание двух сказок, выбор по номеру и названию, неизвестная цель, уточнение, восстановление и повторный выбор. Продолжение уточнения пропускает роутер.
- REQ-007. Реальные PostgreSQL и Redis подтвердили сохранение, доступ владельца, недоступность чужой версии, HTTP и SSE. Модель заменена детерминированными ответами. Семантическая точность реальной модели не измерялась.

## Команды

- `LITELLM_LOCAL_MODEL_COST_MAP=True make test-integration PYTEST_ARGS="backend/tests/unit/agent backend/tests/unit/application backend/tests/unit/test_backend_config.py backend/tests/unit/test_bootstrap.py backend/tests/unit/api/test_stories_api.py backend/tests/unit/test_observability.py backend/tests/unit/rag/test_story_canon_tool.py backend/tests/integration/api backend/tests/integration/db/test_postgres_stories.py backend/tests/integration/db/test_postgres_history.py backend/tests/integration/cache/test_redis_dialog_streams.py"` — 543 теста пройдены без пропусков. Это общий прогон для роутера и сборки промпта.
- `npm --prefix frontend test -- tests/agent-api.test.js` — 31 тест пройден.
- `uv run --project backend --locked --no-sync --no-cache ruff check backend`, такой же запуск `ruff format --check backend` и `git diff --check` прошли. Проверены ссылки в документации.
