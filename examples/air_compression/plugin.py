"""MetroPT-3 replay and current sample reporting."""

from pydantic import BaseModel, ConfigDict

from atlas.core.plugins import Registries
from atlas.core.tools import Tool
from examples.air_compression.data_provider.replay import ReplaySettings, create_replay
from examples.air_compression.model.anomaly import AnomalyModel, AnomalySettings
from examples.air_compression.tools.diagnostics import Diagnostics, Snapshot
from examples.air_compression.tools.history import History


class ToolSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MetroPT3Plugin:
    def register(self, registries: Registries) -> None:
        registries.providers.register("metropt3_csv", create_replay, ReplaySettings)
        registries.models.register("metropt3_anomaly", AnomalyModel, AnomalySettings)
        registries.tools.register(
            "metropt3_snapshot",
            lambda _, r: Tool(
                Snapshot(r.data_provider, r.model), ToolSettings, lambda _: {}
            ),
            ToolSettings,
        )
        registries.tools.register(
            "metropt3_diagnostics",
            lambda _, r: Tool(
                Diagnostics(r.data_provider, r.model), ToolSettings, lambda _: {}
            ),
            ToolSettings,
        )
        registries.tools.register(
            "metropt3_history",
            lambda _, r: Tool(History(r.data_provider), ToolSettings, lambda _: {}),
            ToolSettings,
        )
