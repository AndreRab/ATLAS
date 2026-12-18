"""Configurable workflow with the routing, execution and synthesis graph."""

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from atlas.core.config import BundleConfig, ComponentId
from atlas.core.contracts import (
    AgentRequest,
    AgentResponse,
    ExecutionContext,
    ToolResult,
)
from atlas.reasoning.completion import CompletionProvider
from atlas.reasoning.execution import Tool, ToolExecutor


class PromptPaths(BaseModel):
    model_config = ConfigDict(extra="forbid")

    routing: Path
    synthesis: Path


class WorkflowSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompts: PromptPaths
    bundles: list[ComponentId] = Field(min_length=1)
    max_parallel_tools: int = Field(default=4, ge=1, le=64)
    tool_timeout: float = Field(default=20, gt=0, le=300)
    failure_mode: Literal["abort", "partial"] = "abort"


@dataclass(frozen=True)
class WorkflowResources:
    llm: CompletionProvider | None
    tools: dict[str, Tool]
    bundles: dict[str, BundleConfig]
    directory: Path


class WorkflowState(TypedDict, total=False):
    context: ExecutionContext
    history: list[dict[str, str]]
    bundle: str
    query: str
    results: dict[str, ToolResult]
    answer: str


class WorkflowAgent:
    def __init__(
        self, settings: WorkflowSettings, resources: WorkflowResources
    ) -> None:
        from langgraph.graph import END, START, StateGraph

        if resources.llm is None:
            raise ValueError("Workflow requires an LLM provider")
        self.llm = resources.llm
        self.tools = resources.tools
        self.bundles = {key: resources.bundles[key] for key in settings.bundles}
        self.routing = (resources.directory / settings.prompts.routing).read_text(
            encoding="utf-8"
        )
        self.synthesis = (resources.directory / settings.prompts.synthesis).read_text(
            encoding="utf-8"
        )
        self.routing.format(tool_bundles="")
        self.failure_mode = settings.failure_mode
        self.executor = ToolExecutor(settings.max_parallel_tools, settings.tool_timeout)
        graph = StateGraph(WorkflowState)
        graph.add_node("route", self._route)
        graph.add_node("execute", self._execute)
        graph.add_node("synthesize", self._synthesize)
        graph.add_edge(START, "route")
        graph.add_edge("route", "execute")
        graph.add_edge("execute", "synthesize")
        graph.add_edge("synthesize", END)
        self.graph = graph.compile()

    async def _route(self, state: WorkflowState):
        descriptions = "\n".join(
            f"- {key}: {value.description}" for key, value in self.bundles.items()
        )
        prompt = self.routing.format(tool_bundles=descriptions)
        prompt += (
            "\nAlso return query: a standalone search question for tools. "
            "Resolve references in the latest question using conversation history. "
            "Preserve the user intent and language; do not invent facts."
        )
        choice = await self.llm.complete(
            [{"role": "system", "content": prompt}, *state["history"]],
            context=state["context"],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "tool_bundle_selection",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "bundle": {"type": "string", "enum": list(self.bundles)},
                            "query": {"type": "string", "minLength": 1},
                        },
                        "required": ["bundle", "query"],
                        "additionalProperties": False,
                    },
                },
            },
        )
        selected = json.loads(choice)
        bundle = selected["bundle"]
        query = selected["query"].strip()
        if bundle not in self.bundles or not query:
            raise ValueError("Invalid workflow routing result")
        state["context"].metric("bundle.selected", 1, tags={"bundle": bundle})
        return {"bundle": bundle, "query": query}

    async def _execute(self, state: WorkflowState):
        ids = self.bundles[state["bundle"]].tools
        results = await asyncio.gather(
            *(
                self.executor.execute(
                    key, self.tools[key], state["query"], state["context"]
                )
                for key in ids
            )
        )
        return {"results": dict(zip(ids, results, strict=True))}

    async def _synthesize(self, state: WorkflowState):
        results = state["results"]
        if self.failure_mode == "abort" and any(
            result.status == "error" for result in results.values()
        ):
            return {"answer": ""}
        evidence = {
            self.tools[key].evidence_name or key: result.payload
            if result.status == "ok"
            else {"error": result.error}
            for key, result in results.items()
        }
        answer = await self.llm.complete(
            [
                {"role": "system", "content": self.synthesis},
                *state["history"],
                {
                    "role": "system",
                    "content": "Workflow tool results (JSON):\n"
                    + json.dumps(
                        evidence,
                        ensure_ascii=False,
                        allow_nan=False,
                        indent=2,
                    ),
                },
            ],
            context=state["context"],
        )
        return {"answer": answer}

    async def run(
        self, request: AgentRequest, context: ExecutionContext
    ) -> AgentResponse:
        state = await self.graph.ainvoke(
            {
                "context": context,
                "history": [
                    *(message.model_dump() for message in request.history),
                    {"role": "user", "content": request.query},
                ],
            }
        )
        if not state["answer"].strip():
            return AgentResponse(status="error", error="Response generation failed")
        return AgentResponse(
            status="ok",
            answer=state["answer"],
            evidence=[result.payload for result in state["results"].values()],
            metadata={"bundle": state["bundle"]},
        )

    async def close(self) -> None:
        await self.executor.close()
