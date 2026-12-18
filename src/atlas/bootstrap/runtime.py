"""Compose trusted plugins, adapters and application services."""

import inspect
from collections.abc import Mapping
from contextlib import AsyncExitStack
from pathlib import Path

from atlas.application.conversations import Conversations
from atlas.application.monitoring import Monitoring
from atlas.application.simulation import Simulations
from atlas.bootstrap.registration import build_registries, validate_workflow
from atlas.core.config import AtlasConfig
from atlas.core.plugins import AgentResources, DomainPlugin, ToolResources
from atlas.infrastructure.analytics import SQLiteAnalytics
from atlas.infrastructure.configuration import load_config
from atlas.infrastructure.conversations import ChatStore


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
        self._stack = AsyncExitStack()
        self.registries = build_registries(config, plugins)
        self._validate()

    @classmethod
    def from_config(
        cls,
        path: Path,
        plugins: Mapping[str, DomainPlugin],
    ) -> "Atlas":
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
                if registry is registries.agents and component.type == "workflow":
                    validate_workflow(settings, config, self.directory)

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
                    AgentResources(llm, tools, config.bundles, self.directory),
                )
            )
            database = self.directory / config.database
            self.chat = self.own(ChatStore(database))
            self.analytics = (
                self.own(SQLiteAnalytics(database, config.analytics))
                if config.analytics.enabled
                else None
            )
            self.conversations = Conversations(
                self.agent, self.chat, self.analytics, config.active_agent, self.timeout
            )
            self.monitoring = Monitoring(config, self.chat, self.analytics)
            self.simulations = Simulations(
                self.providers,
                config.live_provider,
                config.llm.type if config.llm else None,
            )
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()
