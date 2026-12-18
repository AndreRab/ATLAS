"""Deployment configuration validated before runtime composition."""

from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

ComponentId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]*$")]


class ComponentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ComponentId
    settings: dict[str, JsonValue] = Field(default_factory=dict)


class ToolConfig(ComponentConfig):
    dependencies: dict[Literal["data_provider", "model"], ComponentId] = Field(
        default_factory=dict
    )


class BundleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    tools: list[ComponentId] = Field(min_length=1)


class WidgetConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ComponentId
    type: Literal["line_chart", "bar_chart", "counter", "table"]
    metric: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=100)
    unit: str | None = None


class DashboardConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="Dashboard", min_length=1, max_length=100)
    widgets: list[WidgetConfig] = Field(default_factory=list, max_length=24)


class AnalyticsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    storage: Literal["sqlite"] = "sqlite"
    retention_days: int = Field(default=30, ge=1, le=365)
    capacity: int = Field(default=20_000, ge=100, le=1_000_000)


class AtlasConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    plugins: list[ComponentId] = Field(default_factory=list)
    llm: ComponentConfig | None = None
    data_providers: dict[ComponentId, ComponentConfig] = Field(default_factory=dict)
    live_provider: ComponentId | None = None
    models: dict[ComponentId, ComponentConfig] = Field(default_factory=dict)
    tools: dict[ComponentId, ToolConfig] = Field(default_factory=dict)
    bundles: dict[ComponentId, BundleConfig] = Field(default_factory=dict)
    agents: dict[ComponentId, ComponentConfig]
    active_agent: ComponentId
    database: str = "atlas.sqlite3"
    analytics: AnalyticsConfig = Field(default_factory=AnalyticsConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        if self.live_provider is not None and self.live_provider not in self.data_providers:
            raise ValueError(f"Unknown live provider {self.live_provider!r}")
        if self.active_agent not in self.agents:
            raise ValueError(f"Unknown active agent {self.active_agent!r}")
        if len(set(self.plugins)) != len(self.plugins):
            raise ValueError("Plugin IDs must be unique")
        if len({widget.id for widget in self.dashboard.widgets}) != len(
            self.dashboard.widgets
        ):
            raise ValueError("Dashboard widget IDs must be unique")
        for bundle_id, bundle in self.bundles.items():
            if len(set(bundle.tools)) != len(bundle.tools):
                raise ValueError(f"Bundle {bundle_id!r} contains duplicate tools")
            unknown = set(bundle.tools) - self.tools.keys()
            if unknown:
                raise ValueError(
                    f"Bundle {bundle_id!r} references unknown tools {sorted(unknown)}"
                )
        dependencies = {"data_provider": self.data_providers, "model": self.models}
        for tool_id, tool in self.tools.items():
            for kind, component_id in tool.dependencies.items():
                if component_id not in dependencies[kind]:
                    raise ValueError(
                        f"Tool {tool_id!r} references unknown {kind} {component_id!r}"
                    )
        return self
