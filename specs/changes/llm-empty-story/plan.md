# План проверки пустого ответа модели

1. Добавить к API-тестам LiteLLM синтетический ответ из одних рассуждений, а к тестам адаптера — пробельный ответ. Проверить `message_error`, отсутствие записи в истории и отсутствие рассуждений в SSE и логах.
2. В `agent/providers/litellm.py` проверять наличие видимого текста перед завершением итерации без вызова инструментов. Переиспользовать стандартную безопасную ошибку адаптера. Оставить `Agent`, тестовый LLM-провайдер и форматы HTTP/SSE прежними.
3. Обновить `docs/agent.md`, указав границу проверки в LiteLLM.
4. Запустить `uv run --project backend --locked pytest backend/tests/unit/agent backend/tests/unit/application backend/tests/integration/api/test_litellm_provider.py backend/tests/integration/api/test_sse.py`. Проверить критерии REQ-001–003 и записать результаты.
