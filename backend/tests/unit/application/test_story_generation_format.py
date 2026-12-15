from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import pytest
from pydantic import ValidationError

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.agent.models import Skill
from smeshariki_ai.application.story_generation import StoryGeneration
from smeshariki_ai.stories.models import StoryDraft, StoryVersion
from smeshariki_ai.stories.store import StoryStore

STORY_SOURCE = "  **Крош** <script>alert(1)</script>\n"


class StoryAgent:
    def __init__(self, answer: str):
        self.answer = answer

    async def run(
        self, history: Sequence[Message], request: UserRequest
    ) -> AsyncIterator[AgentStreamEvent]:
        yield AgentResponse(content=self.answer)


async def test_generation_keeps_source_and_marks_markdown() -> None:
    generation = StoryGeneration(
        StoryAgent("Сказка\n\n" + STORY_SOURCE), cast(StoryStore, None)
    )
    draft = await generation.generate(
        (), UserRequest(content="Сказка", skill=Skill.WRITER)
    )
    assert draft.title == "Сказка"
    assert draft.format == "markdown"
    assert draft.text == STORY_SOURCE


@pytest.mark.parametrize("body", ["", " " * 3, "a" * 60001])
def test_story_draft_rejects_empty_or_overlong_text(body: str) -> None:
    with pytest.raises(ValidationError):
        StoryDraft(title="Сказка", text=body)


@pytest.mark.parametrize(
    "answer", ["Заголовок", "Название\n   ", "\nБез названия", "x" * 201 + "\nТекст"]
)
async def test_new_version_requires_title_and_body(answer):
    generation = StoryGeneration(StoryAgent(answer), cast(StoryStore, None))
    with pytest.raises(ValidationError):
        await generation.generate((), UserRequest(content="Сказка", skill=Skill.WRITER))


async def test_editor_retains_base_and_returns_whole_revision():
    original = StoryVersion(
        uuid4(),
        uuid4(),
        1,
        "Название",
        "Начало.\n\n— Ух.",
        None,
        datetime.now(UTC),
        "markdown",
    )
    generation = StoryGeneration(StoryAgent("Начало.\n\n— Ах!"), cast(StoryStore, None))
    draft = await generation.generate(
        (),
        UserRequest(
            content="Измени только последнюю реплику",
            skill=Skill.EDITOR,
            story_context=original,
        ),
    )
    assert draft.title == original.title
    assert draft.base_version_id == original.version_id
    assert draft.text == original.text.replace("— Ух.", "— Ах!")
