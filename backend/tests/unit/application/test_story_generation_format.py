from collections.abc import AsyncIterator, Sequence
from typing import cast

import pytest
from pydantic import ValidationError

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.application.story_generation import StoryGeneration
from smeshariki_ai.stories.models import StoryDraft
from smeshariki_ai.stories.store import StoryStore

STORY_SOURCE = "  **Крош** <script>alert(1)</script>\n"


class StoryAgent:
    async def run(
        self, history: Sequence[Message], request: UserRequest
    ) -> AsyncIterator[AgentStreamEvent]:
        assert request.generate_story
        yield AgentResponse(content=STORY_SOURCE)


async def test_generation_keeps_source_and_marks_markdown() -> None:
    generation = StoryGeneration(StoryAgent(), cast(StoryStore, None))
    draft = await generation.generate(
        (), UserRequest(content="Сказка"), base=None, title="Сказка"
    )
    assert draft.format == "markdown"
    assert draft.text == STORY_SOURCE


@pytest.mark.parametrize("body", ["", " " * 3, "a" * 60001])
def test_story_draft_rejects_empty_or_overlong_text(body: str) -> None:
    with pytest.raises(ValidationError):
        StoryDraft(title="Сказка", text=body)
