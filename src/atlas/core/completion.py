from collections.abc import Mapping, Sequence
from typing import Protocol

from atlas.core.contracts import ExecutionContext


class CompletionProvider(Protocol):
    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        response_format: dict | None = None,
        context: ExecutionContext | None = None,
    ) -> str: ...
