# План сборки системного промпта

1. REQ-001–003. Расширить `tests/unit/agent/test_prompts.py` проверками трёх вариантов, неизвестного навыка и загрузки вне каталога проекта. В `test_runtime.py` проверить, что содержимое сообщений сохраняется буквально.
2. Объявить Jinja2 в `backend/pyproject.toml`, обновить `uv.lock`. В `agent/prompts/` оставить один базовый шаблон и по одному короткому тексту на навык. Собирать их из доверенных ресурсов пакета. Проверить содержимое wheel.
3. REQ-004. В `agent/runtime.py` применить выбранный навык, отделить текст версии от инструкций, ограничить объём только для сказок. Адаптировать существующие тесты длительности и повторного вызова с инструментами.
4. REQ-005–006. В `application/story_generation.py` отделить первую строку новой сказки от Markdown, сохранить исходный текст правки и метаданные выбранной версии. Проверить некорректный результат и сравнить точечную правку на синтетическом примере.
5. Обновить `docs/agent.md`, `docs/configuration.md` и `docs/stories.md`. Сверить инструкции трёх режимов с форматом чата и читалки.

## Проверки из корня

- `uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application backend/tests/unit/test_backend_config.py backend/tests/unit/test_bootstrap.py`
- `uv build --project backend --wheel --out-dir <временный каталог>` и проверка ресурсов архива.
- Сквозные проверки PostgreSQL, API и SSE, Ruff и проверка diff из [плана маршрутизации](../skill-router/plan.md).
