# Агент

[← Глобальный каталог](./README.md)

Agent runtime — внутренняя часть backend, независимая от HTTP и хранения
диалогов. Он выполняет ограниченный tool-calling loop и получает все
инфраструктурные зависимости снаружи.

## Где находится реализация

- [`agent/runtime.py`](../backend/src/smeshariki_ai/agent/runtime.py) — цикл и
  класс `Agent`;
- [`agent/providers/`](../backend/src/smeshariki_ai/agent/providers/) —
  абстракция `LLMProvider`, `FakeLLMProvider`, production-адаптер LiteLLM и его
  отдельная конфигурация;
- [`agent/tools.py`](../backend/src/smeshariki_ai/agent/tools.py) — `Tool` и
  `ToolRegistry`;
- [`agent/models.py`](../backend/src/smeshariki_ai/agent/models.py) —
  неизменяемые Pydantic-модели сообщений, вызовов и ответов.
- [Skill Router](../backend/src/smeshariki_ai/agent/router.py) выбирает навык.
- [Prompt Builder](../backend/src/smeshariki_ai/agent/prompts/__init__.py)
  собирает системные инструкции основной модели из ресурсов пакета.

## Выбор навыка и системный промпт

Перед основной генерацией `AgentService` передаёт роутеру запрос и снимок
истории этого диалога. В отдельный запрос модели входят только короткое
описание навыков, последняя сохранённая реплика ассистента при её наличии и
новое сообщение. После сохранения сказки такой репликой служит «Сказка готова.».
Настройки подключения совпадают с основными. Температура равна нулю,
thinking выключен, инструментов нет, лимит ответа составляет 16 токенов.

После удаления внешних пробелов допустимо одно слово в нижнем регистре.
При ошибке или постороннем тексте ход завершается `message_error`.
Фрагменты классификации остаются внутри роутера. Ответ на уточнение с
выбранной версией продолжает правку напрямую. Повторные обращения к модели
после вызовов RAG сохраняют навык.

| Навык | Что делает основная модель |
| --- | --- |
| [assistant](../backend/src/smeshariki_ai/agent/prompts/assistant.md) | Кратко отвечает в чате обычным текстом. Может обсуждать приложенную версию. |
| [writer](../backend/src/smeshariki_ai/agent/prompts/writer.md) | Пишет название в первой строке, затем полный текст новой сказки. |
| [editor](../backend/src/smeshariki_ai/agent/prompts/editor.md) | Возвращает целиком исправленный текст без названия. Исходную версию определяет [приложение](./stories.md). |

При создании агента Jinja2 один раз подставляет каждый из трёх текстов в
`{{ skill }}` [общего шаблона](../backend/src/smeshariki_ai/agent/prompts/system.md).
При запуске выбирается готовый вариант по `UserRequest.skill`. Данные
пользователя, название и тело приложенной сказки, история и результаты
инструментов передаются сообщениями и не обрабатываются Jinja2.

## Внутренние контракты

```python
Agent(
    llm_provider: LLMProvider,
    tool_registry: ToolRegistry,
    config: AgentConfig,
)

Agent.run(
    history: Sequence[Message],
    request: UserRequest,
) -> AsyncIterator[AgentTextDelta | AgentResponse]
```

`Agent.run` не изменяет переданную историю. Для запуска он формирует рабочий
контекст из системного сообщения, снимка истории и нового пользовательского
запроса. Приложенная версия передаётся отдельной цитатой перед запросом
без служебного идентификатора. Для писателя и редактора при выборе 2, 5 или
10 минут второе системное сообщение задаёт ориентир в 150 слов в минуту.
Лимит `max_tokens` составляет соответственно 1200, 3000 или 6000 на каждую
итерацию. Для беседы и при свободной длительности лимит сказки не применяется.
Системные сообщения и обмен с инструментами не попадают в историю.
`Agent.run` возвращает фрагменты текста и итоговый `AgentResponse`.
Приложение передаёт в SSE только фрагменты ответа в чате. Для сказки
оно дожидается результата и сохраняет версию перед выдачей карточки.

```python
LLMProvider.stream(
    messages: Sequence[Message],
    tools: Sequence[ToolDefinition],
    max_tokens: int | None = None,
) -> AsyncIterator[LLMTextDelta | LLMResponse]
```

Провайдер получает контекст и определения доступных инструментов на каждой
итерации. Типы SDK конкретного поставщика не входят во внутренний контракт.
Текстовые delta завершаются ровно одним доменным `LLMResponse`; непотокового
метода генерации на уровне провайдера нет.
Штатная сборка использует `LiteLLMProvider`, а `FakeLLMProvider` сохраняется для
детерминированных тестов и явной подмены зависимости.

```python
LiteLLMProvider(
    config=LiteLLMProviderConfig(
        model="provider/model",
        api_key=None,
        base_url=None,
        timeout_seconds=60,
        num_retries=0,
        temperature=0.8,
        thinking=False,
    )
)
```

`LiteLLMProviderConfig` неизменяем и содержит только настройки провайдера.
Общий [`load_config`](./configuration.md) читает environment на внешней границе;
сам адаптер получает готовый объект и не загружает `.env`.
Production-конфигурация требует `LLM_MODEL`, а необязательные `LLM_API_KEY` и
`LLM_BASE_URL` зависят от выбранного через LiteLLM поставщика. `LLM_TEMPERATURE`
задаёт температуру генерации (`0…2`, по умолчанию `0.8`), а `LLM_THINKING`
включает скрытые рассуждения DeepSeek (по умолчанию выключены). Для
не-DeepSeek модели `LLM_THINKING=true` отклоняется при загрузке конфигурации.

```python
class Tool(ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    arguments_model: ClassVar[type[BaseModel]]

    async def execute(self, arguments: BaseModel) -> Any: ...

ToolRegistry(tools: Sequence[Tool])
await ToolRegistry.execute(tool_call: ToolCall) -> ToolResult
```

Каждый инструмент наследуется от `Tool` и объявляет Pydantic-модель аргументов.
`ToolRegistry` принимает последовательность экземпляров, запрещает повторяющиеся
имена, строит JSON Schema для LLM и является единственной точкой выполнения
tool call. Неизвестное имя, невалидные аргументы и ошибка исполнения
преобразуются в безопасный `ToolResult`.

Production bootstrap регистрирует в `ToolRegistry` `lookup_knowledge`,
`get_story_canon` и `search_lore`. `lookup_knowledge` ищет полный
структурированный канон, `get_story_canon` — компактный профиль героя для
сказки: возраст, характер, речь, фразы и отношения `to/type`, без описаний,
источников, локаций и артефактов. `search_lore` даёт нарративные фрагменты;
его контекст ограничен пятью фрагментами, одним на документ, и 4800 символами.
Когда вызывать инструмент, модель узнаёт из его описания; решение о вызове
остаётся за моделью. Результаты поиска передаются как данные и не становятся
частью системного промпта.

## Правила agent loop

- стандартный лимит — четыре итерации, значение задаётся через `AgentConfig`;
- один `LLMResponse` содержит либо финальный `content`, либо один или
  несколько tool calls;
- agent loop поддерживает пустой финальный ответ тестового провайдера;
- одновременный текст и tool calls либо отсутствие обоих вариантов считаются
  некорректным ответом провайдера;
- вызовы одного ответа выполняются последовательно в порядке модели; первые
  `AgentConfig.max_tool_calls_per_response` (по умолчанию 4) — через
  `ToolRegistry`, остальные получают `ToolResult` с ошибкой
  `tool_call_limit_exceeded`;
- после вызовов в рабочий контекст добавляются одно сообщение ассистента со
  всеми вызовами ответа и его рассуждениями (`reasoning_content`, если модель
  их прислала) и по сообщению с результатом на каждый вызов, и агент снова
  обращается к LLM;
- отсутствие финального ответа в пределах лимита завершает запуск
  контролируемой ошибкой.

`LiteLLMProvider` использует только асинхронный
`litellm.acompletion(..., stream=True)`. Он переводит доменные сообщения и
определения инструментов в Chat Completions format, передаёт `temperature`,
`max_tokens` и для DeepSeek — `thinking`, немедленно передаёт текстовые
fragments и собирает фрагментированные function calls по их `index` в доменные
`ToolCall`. При включённом thinking к явно заданному `max_tokens` добавляется
резерв `3000` токенов на скрытые рассуждения. Повторяющиеся `id`, пустые `id`
или имя и аргументы, не являющиеся JSON-объектом, делают ответ некорректным.
Фрагменты `reasoning_content` ответа с вызовами собираются отдельно и
возвращаются модели полем `reasoning_content` сообщения ассистента: модели в
режиме рассуждений (например, DeepSeek) без этого отвечают `400`. Рассуждения
финального ответа отбрасываются. Инструменты LiteLLM не выполняет: это остаётся
ответственностью agent loop. Один экземпляр адаптера не хранит состояние между
запросами и может конкурентно обслуживать независимые диалоги.

Адаптер возвращает безопасную `LLMProviderError` при некорректной структуре,
невалидных JSON-аргументах инструмента, сбое провайдера, завершении по лимиту
токенов и отсутствии видимого текста в финальном ответе. В чате такая
генерация завершается `message_error` без сохранения в историю.
`asyncio.CancelledError` не скрывается, чтобы shutdown мог отменить фоновый
запуск. `FakeLLMProvider` по-прежнему не использует сеть и возвращает успешный
пустой финальный ответ.

## Наблюдаемость

Runtime журналирует начало запуска, каждую итерацию, тип ответа LLM и число
вызовов в нём (`tool_call_count`), имя и статус каждого инструмента со своим
`tool_call_id`, успешное завершение и тип ошибки. Текст запроса и истории,
аргументы и результаты инструмента, рассуждения модели, финальный ответ и текст
исключения в лог не передаются.

LiteLLM-адаптер отдельно журналирует начало, завершение и ошибку внешнего
запроса с model, количеством сообщений и инструментов и безопасным типом
ошибки. API key, base URL, содержимое сообщений, tool payload, ответ модели и
текст внешнего исключения не журналируются; callbacks LiteLLM не подключаются.

## Где искать подробности

- [Выбор навыка](../specs/changes/skill-router/spec.md)
- [Сборка промпта](../specs/changes/prompt-builder/spec.md)
- [Решение об отдельном вызове модели](./adr/007-skill-routing.md)

- [спецификация](../specs/changes/agent-runtime/spec.md);
- [план](../specs/changes/agent-runtime/plan.md);
- [результат проверки](../specs/changes/agent-runtime/verification.md);
- [спецификация LiteLLM-провайдера](../specs/changes/litellm-provider/spec.md);
- [план LiteLLM-провайдера](../specs/changes/litellm-provider/plan.md);
- [результат проверки LiteLLM-провайдера](../specs/changes/litellm-provider/verification.md);
- [спецификация resource системного промпта](../specs/changes/agent-system-prompt-resource/spec.md);
- [план resource системного промпта](../specs/changes/agent-system-prompt-resource/plan.md);
- [результат проверки resource системного промпта](../specs/changes/agent-system-prompt-resource/verification.md);
- [спецификация streaming и SSE](../specs/changes/agent-sse-test-ui/spec.md);
- [план streaming и SSE](../specs/changes/agent-sse-test-ui/plan.md);
- [результат проверки streaming и SSE](../specs/changes/agent-sse-test-ui/verification.md);
- [спецификация нескольких вызовов в одном ответе](../specs/changes/agent-multiple-tool-calls/spec.md);
- [план нескольких вызовов в одном ответе](../specs/changes/agent-multiple-tool-calls/plan.md);
- [результат проверки нескольких вызовов в одном ответе](../specs/changes/agent-multiple-tool-calls/verification.md);
- [спецификация улучшения агента](../specs/changes/agent-improving/spec.md);
- [план улучшения агента](../specs/changes/agent-improving/plan.md);
- [результат проверки улучшения агента](../specs/changes/agent-improving/verification.md).
