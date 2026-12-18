"""LLM completion interface and OpenAI-compatible provider."""

import os
from collections.abc import Mapping, Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from atlas.core.contracts import ExecutionContext


class CompletionProvider(Protocol):
    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        response_format: dict | None = None,
        context: ExecutionContext | None = None,
    ) -> str: ...


class OpenAISettings(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    model: str
    endpoint: str
    key_env: str
    timeout: float = Field(default=30, gt=0, le=300)


class OpenAICompatible:
    def __init__(self, settings: OpenAISettings) -> None:
        from openai import AsyncOpenAI

        key = os.getenv(settings.key_env)
        if not key:
            raise ValueError(f"Missing environment variable {settings.key_env!r}")
        self.model = settings.model
        self.client = AsyncOpenAI(
            base_url=settings.endpoint, api_key=key, timeout=settings.timeout
        )

    async def complete(self, messages, *, response_format=None, context=None) -> str:
        from openai import APITimeoutError

        options = {"response_format": response_format} if response_format else {}
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=list(messages),
                **options,
            )
        except APITimeoutError:
            raise TimeoutError("LLM completion timed out") from None
        if response.usage and context:
            context.metric("llm.input_tokens", response.usage.prompt_tokens, "tokens")
            context.metric(
                "llm.output_tokens", response.usage.completion_tokens, "tokens"
            )
        return response.choices[0].message.content or ""

    async def close(self) -> None:
        await self.client.close()
