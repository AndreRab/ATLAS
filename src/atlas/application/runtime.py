"""Trusted plugin registration, composition and request lifecycle."""

import asyncio
import inspect
import os
import re
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Protocol
from uuid import uuid4

from atlas.core.config import AtlasConfig
from atlas.core.contracts import (
    AgentRequest,
    BaseAgent,
    BaseDataProvider,
    BaseDomainModel,
    ChatMessage,
    ExecutionContext,
)
from atlas.core.registry import Registry
from atlas.infrastructure.analytics import SQLiteAnalytics
from atlas.infrastructure.conversations import ChatStore
from atlas.models.threshold import ThresholdModel, ThresholdSettings
from atlas.reasoning.completion import (
    CompletionProvider,
    OpenAICompatible,
    OpenAISettings,
)
from atlas.reasoning.execution import Tool
from atlas.reasoning.workflow import WorkflowAgent, WorkflowResources, WorkflowSettings


@dataclass(frozen=True)
class ToolResources:
    data_provider: BaseDataProvider | None
    model: BaseDomainModel | None
    directory: Path


@dataclass
class Registries:
    providers: Registry[BaseDataProvider, Path] = field(default_factory=Registry)
    models: Registry[BaseDomainModel, Path] = field(default_factory=Registry)
    tools: Registry[Tool, ToolResources] = field(default_factory=Registry)
    agents: Registry[BaseAgent, WorkflowResources] = field(default_factory=Registry)
    llms: Registry[CompletionProvider, Path] = field(default_factory=Registry)


class DomainPlugin(Protocol):
    def register(self, registries: Registries) -> None: ...


class ConversationBusy(Exception):
    pass


class GenerationFailed(Exception):
    pass


_VARIABLE = re.compile(r"\$\{([A-Z_][A-Z_0-9]*)\}")


def load_config(path: Path) -> AtlasConfig:
    import yaml

    def resolve(value):
        if isinstance(value, dict):
            return {key: resolve(item) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, str):

            def replace(match):
                name = match[1]
                if name not in os.environ:
                    raise ValueError(f"Missing environment variable {name!r}")
                return os.environ[name]

            return _VARIABLE.sub(replace, value)
        return value

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            self.flatten_mapping(node)
            mapping = super().construct_mapping(node, deep=deep)
            if len(mapping) != len(node.value):
                raise ValueError("Duplicate configuration key")
            return mapping

    with path.open(encoding="utf-8") as stream:
        return AtlasConfig.model_validate(
            resolve(yaml.load(stream, Loader=UniqueLoader))
        )


async def close_component(component: object) -> None:
    close = getattr(component, "close", None)
    if close:
        result = close()
        if inspect.isawaitable(result):
            await result


class Atlas:
    def __init__(
        self,
        config: AtlasConfig,
        directory: Path,
        plugins: Mapping[str, DomainPlugin],
        timeout: float = 65,
    ) -> None:
        self.config = config
        self.directory = directory.resolve()
        self.timeout = timeout
        self._busy: set[int] = set()
        self._stack = AsyncExitStack()
        self.registries = Registries()
        self.registries.agents.register("workflow", WorkflowAgent, WorkflowSettings)
        self.registries.llms.register(
            "openai_compatible",
            lambda settings, _: OpenAICompatible(settings),
            OpenAISettings,
        )
        self.registries.models.register(
            "threshold", lambda settings, _: ThresholdModel(settings), ThresholdSettings
        )
        for key in config.plugins:
            if key not in plugins:
                raise ValueError(f"Plugin {key!r} is not enabled by the application")
            plugins[key].register(self.registries)
        self._validate()

    @classmethod
    def from_config(cls, path: Path, plugins: Mapping[str, DomainPlugin]) -> "Atlas":
        return cls(load_config(path), path.parent, plugins)

    def _validate(self) -> None:
        config = self.config
        registries = self.registries
        for registry, group in (
            (registries.providers, config.data_providers),
            (registries.models, config.models),
            (registries.tools, config.tools),
            (registries.agents, config.agents),
            (registries.llms, {"llm": config.llm} if config.llm else {}),
        ):
            for component in group.values():
                settings = registry.validate(component.type, component.settings)
                if isinstance(settings, WorkflowSettings):
                    missing = set(settings.bundles) - config.bundles.keys()
                    if missing or not config.llm:
                        raise ValueError(
                            f"Workflow requires an LLM and known bundles. Missing: {sorted(missing)}"
                        )
                    for prompt in (
                        settings.prompts.routing,
                        settings.prompts.synthesis,
                    ):
                        if not (self.directory / prompt).is_file():
                            raise ValueError(f"Workflow prompt missing: {prompt}")

    def own(self, component):
        self._stack.push_async_callback(close_component, component)
        return component

    async def __aenter__(self) -> "Atlas":
        config = self.config
        registries = self.registries
        try:
            self.providers = {
                key: self.own(
                    registries.providers.create(
                        settings.type, settings.settings, self.directory
                    )
                )
                for key, settings in config.data_providers.items()
            }
            models = {
                key: self.own(
                    registries.models.create(
                        settings.type, settings.settings, self.directory
                    )
                )
                for key, settings in config.models.items()
            }
            tools = {}
            for key, settings in config.tools.items():
                resources = ToolResources(
                    self.providers.get(settings.dependencies.get("data_provider")),
                    models.get(settings.dependencies.get("model")),
                    self.directory,
                )
                tool = registries.tools.create(
                    settings.type, settings.settings, resources
                )
                self.own(tool.execute_with)
                tools[key] = tool
            llm = (
                self.own(
                    registries.llms.create(
                        config.llm.type, config.llm.settings, self.directory
                    )
                )
                if config.llm
                else None
            )
            active = config.agents[config.active_agent]
            self.agent = self.own(
                registries.agents.create(
                    active.type,
                    active.settings,
                    WorkflowResources(llm, tools, config.bundles, self.directory),
                )
            )
            database = self.directory / config.database
            self.chat = self.own(ChatStore(database))
            self.analytics = (
                self.own(SQLiteAnalytics(database, config.analytics))
                if config.analytics.enabled
                else None
            )
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    def delete(self, conversation_id: int) -> None:
        if conversation_id in self._busy:
            raise ConversationBusy()
        self.chat.delete(conversation_id)

    async def invoke(self, prompt: str, conversation_id: int | None) -> dict:
        if conversation_id in self._busy:
            raise ConversationBusy()
        if conversation_id is not None:
            self._busy.add(conversation_id)
        try:
            return await self._invoke(prompt, conversation_id)
        finally:
            self._busy.discard(conversation_id)

    async def _invoke(self, prompt: str, conversation_id: int | None) -> dict:
        history = (
            self.chat.messages(conversation_id) if conversation_id is not None else []
        )
        request = AgentRequest(
            request_id=str(uuid4()),
            session_id=str(conversation_id or uuid4()),
            query=prompt,
            history=[
                ChatMessage(role=message["role"], content=message["content"])
                for message in history
            ],
        )
        context = ExecutionContext(
            request_id=request.request_id,
            session_id=request.session_id,
            deadline=datetime.now(UTC) + timedelta(seconds=self.timeout),
        )
        captured = []
        if self.analytics:

            class RequestAnalytics:
                def emit_metric(self, metric, context):
                    if len(captured) < 512:
                        captured.append(metric)

            context.use_analytics(RequestAnalytics())
        tags = {"agent": self.config.active_agent}
        started = perf_counter()
        context.metric("agent.started", 1, tags=tags)
        status = "error"
        try:
            try:
                async with asyncio.timeout(self.timeout):
                    response = await self.agent.run(request, context)
            except TimeoutError:
                raise
            except Exception:
                raise GenerationFailed() from None
            if response.status != "ok" or not response.answer.strip():
                raise GenerationFailed()
            conversation_id = self.chat.append(conversation_id, prompt, response.answer)
            status = "ok"
            return {"response": response.answer, "conversation_id": conversation_id}
        finally:
            context.metric("agent.executions", 1, tags=tags | {"status": status})
            context.metric(
                "agent.duration_ms",
                (perf_counter() - started) * 1000,
                "ms",
                tags | {"status": status},
            )
            if conversation_id is not None:
                context.session_id = str(conversation_id)
            for metric in captured:
                try:
                    self.analytics.emit_metric(metric, context)
                except Exception:
                    break
