# Озвучка открытой версии сказки

[Спецификация](spec.md) и план согласованы пользователем, включая предварительное одобрение плана.

1. REQ-003–005, REQ-008. Добавить падающие тесты в `test_stories_api.py` и `test_postgres_audio.py`.
   Проверить содержимое вызовов TTS для двух версий, права и отказ сервиса, голос, скачивание, откат удаления и очистку.
2. REQ-003, REQ-006, REQ-008. В `speech/`, `db/audio.py`, `db/tables.py` и миграции 0023
   разделить метаданные сообщений и версий по их внешним ключам. Переиспользовать синтез, лимиты,
   приватный Ceph и транзакционную очередь удаления. Сохранить обслуживание записей сообщений.
3. REQ-003–006. В `api/stories.py` и `api/app.py` добавить маршруты версии и доступные голоса,
   проверять доступ через StoryStore, передавать синтезатору тело версии. Проверить работу при отключённой озвучке.
4. REQ-001–002, REQ-004, REQ-006–007. Перенести проверки интерфейса с сообщений на читалку,
   включая повторное открытие, смену голоса, остановку опроса и ошибки. Обновить тесты клиента.
5. REQ-001–002, REQ-004, REQ-006–007. В `entities/dialog`, `features/voiceover`, `widgets/story-reader`
   и страницах чата и полки подключить озвучку по идентификаторам версии через сессию.
   Учесть кэш текстов, освобождать ресурсы при закрытии. Убрать управление аудио из композера и ответов.
6. Обновить `docs/audio.md`, `docs/stories.md`, описание базы, ссылки и руководство frontend.
   Проверить совокупный diff, записать результат в `verification.md`.

## Проверки

- `LITELLM_LOCAL_MODEL_COST_MAP=True make test-integration PYTEST_ARGS="backend/tests/unit/speech backend/tests/unit/api backend/tests/unit/test_bootstrap.py backend/tests/integration/api backend/tests/integration/db"` с временными PostgreSQL и Redis. Включает регрессию API сообщений, миграций, удаления и перезапуска.
- `uv run --project backend --locked ruff check backend` и `uv run --project backend --locked ruff format --check backend`.
- `npm --prefix frontend test -- tests/agent-api.test.js tests/ui.test.js tests/shelf-ui.test.js tests/user-cache.test.js tests/pwa-worker.test.js`.
- `npm --prefix frontend run check`, `npm --prefix frontend run build` и `git diff --check`.
- Проверка чата и читалки в браузере на настольном и мобильном экранах, проверка воспроизведения и закрытия.
