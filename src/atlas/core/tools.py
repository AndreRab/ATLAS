from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, JsonValue

from atlas.core.contracts import BaseTool


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = ""


def query_arguments(query: str) -> Mapping[str, JsonValue]:
    return {"query": query}


@dataclass(frozen=True)
class Tool:
    execute_with: BaseTool
    arguments: type[BaseModel] = ToolArguments
    workflow_arguments: Callable[[str], Mapping[str, JsonValue]] = query_arguments
    evidence_name: str | None = None
