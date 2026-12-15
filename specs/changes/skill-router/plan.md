# План выбора навыка

1. REQ-001–004. В `backend/tests/unit/agent` и `test_bootstrap.py` проверить контекст роутера, изоляцию температуры, разбор одного слова, ошибочные ответы и отсутствие утечек. Начать с падающих тестов.
2. В `agent/models.py`, `agent/router.py` и `bootstrap.py` ввести три значения навыка и отдельный вызов провайдера с копией конфигурации основной модели. Роутер работает без инструментов и принимает только запрос и предыдущую реплику помимо своей инструкции.
3. REQ-004–006. В `application/agent_service.py` выбрать навык после чтения истории. В `application/story_generation.py` определить цель правки в пределах диалога. Сохранить уточнения и обработку прямой ссылки на версию. Удалить прежний выбор через `story_action` из `agent/runtime.py`.
4. Проверить новый маршрут на подставном провайдере в `tests/unit/application` и в существующем сквозном сценарии `tests/integration/db/test_postgres_stories.py`. Связать генерацию с [планом Prompt Builder](../prompt-builder/plan.md).
5. REQ-007. Сверить HTTP, SSE, права, сохранение и восстановление. Обновить `docs/agent.md`, `docs/stories.md`, каталог и ADR о выборе навыка.

## Проверки из корня

- `uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application backend/tests/unit/test_bootstrap.py backend/tests/unit/api/test_stories_api.py`
- `make test-integration PYTEST_ARGS="backend/tests/integration/api backend/tests/integration/db/test_postgres_stories.py backend/tests/integration/db/test_postgres_history.py backend/tests/integration/cache/test_redis_dialog_streams.py"`
- `npm --prefix frontend test -- tests/agent-api.test.js`
- `uv run --project backend --locked ruff check backend`, `uv run --project backend --locked ruff format --check backend`, `git diff --check`.
