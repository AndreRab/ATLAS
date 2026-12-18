from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from atlas.core.completion import CompletionProvider
from atlas.core.config import BundleConfig
from atlas.core.contracts import BaseAgent, BaseDataProvider, BaseDomainModel
from atlas.core.registry import Registry
from atlas.core.tools import Tool


@dataclass(frozen=True)
class AgentResources:
    llm: CompletionProvider | None
    tools: dict[str, Tool]
    bundles: dict[str, BundleConfig]
    directory: Path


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
    agents: Registry[BaseAgent, AgentResources] = field(default_factory=Registry)
    llms: Registry[CompletionProvider, Path] = field(default_factory=Registry)


class DomainPlugin(Protocol):
    def register(self, registries: Registries) -> None: ...
