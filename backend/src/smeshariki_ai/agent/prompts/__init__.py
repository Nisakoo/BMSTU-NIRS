from importlib import resources

from jinja2 import Environment, StrictUndefined

from smeshariki_ai.agent.models import Skill

_SYSTEM_PROMPT_RESOURCE = "system.md"


class SystemPromptResourceError(RuntimeError):
    """Raised when the production system prompt cannot be loaded safely."""


def load_system_prompt() -> str:
    return _read_prompt(_SYSTEM_PROMPT_RESOURCE)


def _read_prompt(name: str) -> str:
    try:
        prompt = (
            resources.files(__package__)
            .joinpath(name)
            .read_text(encoding="utf-8")
            .strip()
        )
    except (OSError, UnicodeError):
        raise SystemPromptResourceError(
            "System prompt resource could not be read."
        ) from None

    if not prompt:
        raise SystemPromptResourceError("System prompt resource is empty.")

    return prompt


class PromptBuilder:
    """Render trusted package resources once. Dialog data never enters Jinja."""

    def __init__(self, base: str) -> None:
        template = Environment(undefined=StrictUndefined).from_string(base)
        self._prompts = {
            skill: template.render(skill=_read_prompt(f"{skill.value}.md"))
            for skill in Skill
        }

    def build(self, skill: Skill) -> str:
        return self._prompts[Skill(skill)]


__all__ = ["PromptBuilder", "SystemPromptResourceError", "load_system_prompt"]
