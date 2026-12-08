# План: Мои сказки и Полка

## Задачи

1. **Backend: миграция, модели и PostgreSQL-хранилище** (`REQ-001`, `REQ-002`):
   - `backend/src/smeshariki_ai/db/migrations/versions/0022_story_pin_timestamp.py`: добавить `pinned_at timestamptz NOT NULL DEFAULT clock_timestamp()` в `story_pins`.
   - `backend/src/smeshariki_ai/stories/models.py`: добавить `pinned_version_id: UUID | None = None` в `StoryVersion`, а в `StorySummary` — `pinned: VersionRef | None = None` и `pinned_at: datetime | None = None`.
   - `backend/src/smeshariki_ai/db/stories.py`: обновить `library()`, `version()`, `pin()` и `_version()`.
2. **Backend: тесты** (`REQ-001`, `REQ-002`):
   - `backend/tests/unit/api/test_stories_api.py`: тесты всех HTTP-ручек `/api/v1/stories*`, OpenAPI-схемы, `401`/`404`/`503`.
   - `backend/tests/integration/db/test_postgres_stories.py`: тест миграции `0021 -> 0022`, `pinned` с отдельным заголовком/номером, сортировка по `pinned_at DESC`, обновление `pinned_at`, `pinned_version_id` в `StoryVersion`.
3. **Frontend: сущности и общие утилиты** (`REQ-003`, `REQ-004`, `REQ-005`, `REQ-006`):
   - `frontend/src/entities/session/session.ts`, `index.ts`: добавить `SHELF_PATH = '/shelf/'` и `STORIES_PATH = '/?view=stories'`.
   - `frontend/src/entities/dialog/model.ts`, `api.ts`, `index.ts`: `StorySummary`, `StoryVersion.pinnedVersionId`, методы `listStories({ pinned })`, `getStoryVersions`, `pinStoryVersion`, `unpinStory`, `deleteStory`.
   - `frontend/src/shared/lib/format-date.ts`: `formatStoryDate`.
4. **Frontend: общие виджеты `story-reader` и `workspace-rail`** (`REQ-003`, `REQ-006`, `REQ-007`):
   - Перенести `StoryReader.svelte`, `StoryText.svelte`, `story-reader.css` в `frontend/src/widgets/story-reader/` с публичным `index.ts`, добавить кнопку полки и переключатель версий (ключ по `storyId`).
   - Вынести левый rail и меню аккаунта в `frontend/src/widgets/workspace-rail/` (`WorkspaceRail.svelte`, `workspace-rail.css`, `index.ts`).
5. **Frontend: «Мои сказки» в `/` и новая страница `/shelf/`** (`REQ-003`, `REQ-004`, `REQ-005`, `REQ-007`):
   - Обновить `frontend/src/pages/chat/` (`state.ts`, `chat.ts`, `Sidebar.svelte`, `StoryLibrary.svelte`, `ChatPage.svelte`, `chat.css`): переименование в «Мои сказки», бейдж полки, дата, удаление с подтверждением, sync `/?view=stories`.
   - Добавить MPA-точку `frontend/src/html/shelf/index.html`, `frontend/src/app/shelf.ts`, `frontend/vite.config.js` и страницу `frontend/src/pages/shelf/` (`state.ts`, `shelf.ts`, `ShelfPage.svelte`, `shelf.css`, `index.ts`).
6. **Frontend: тесты и проверка маршрутов** (`REQ-003`..`REQ-007`):
   - Обновить `frontend/tests/agent-api.test.js`, `frontend/tests/ui.test.js`, `frontend/tests/proxy-smoke.mjs` и добавить `frontend/tests/shelf-ui.test.js`.
7. **Документация и финальная верификация** (`REQ-008`):
   - Обновить `docs/stories.md`, `docs/database.md`, `docs/README.md`, `frontend/README.md`, `frontend/AGENTS.md`.
   - Запустить все проверки и оформить `specs/changes/my-stories-and-shelf/verification.md`.

## Проверки

- `uv run --project backend --locked pytest backend/tests/unit/api/test_stories_api.py backend/tests/unit/application/test_story_generation_format.py`
- `make lint`
- `make test-integration PYTEST_ARGS="backend/tests/integration/db/test_postgres_stories.py"`
- `npm --prefix frontend run check`
- `npm --prefix frontend test -- tests/agent-api.test.js tests/ui.test.js tests/shelf-ui.test.js`
- `npm --prefix frontend run build`
- `npm --prefix frontend run test:proxy`
