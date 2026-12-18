"""Deterministic completion adapter for offline examples and regression tests."""

import json

from pydantic import BaseModel, ConfigDict


class FixtureLLMSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bundle: str


class FixtureLLM:
    def __init__(self, settings: FixtureLLMSettings) -> None:
        self.settings = settings

    async def complete(self, messages, *, response_format=None, context=None) -> str:
        if response_format:
            return json.dumps(
                {"bundle": self.settings.bundle, "query": messages[-1]["content"]}
            )
        evidence = json.loads(messages[-1]["content"].split("\n", 1)[1])
        return (
            "Offline fixture evidence:\n\n```json\n"
            + json.dumps(evidence, indent=2)
            + "\n```"
        )


class FixtureLLMPlugin:
    def register(self, registries) -> None:
        registries.llms.register(
            "fixture", lambda settings, _: FixtureLLM(settings), FixtureLLMSettings
        )
