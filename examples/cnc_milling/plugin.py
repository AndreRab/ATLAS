"""Register CNC milling components."""

from pydantic import BaseModel, ConfigDict

from atlas.core.plugins import Registries
from atlas.core.tools import Tool
from examples.cnc_milling.data_provider.replay import ReplaySettings, create_replay
from examples.cnc_milling.model.anomaly import AnomalyModel, AnomalySettings
from examples.cnc_milling.tools.diagnostics import Diagnostics
from examples.cnc_milling.tools.history import History


class ToolSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CNCMillingPlugin:
    def register(self, registries: Registries) -> None:
        registries.providers.register("cnc_csv", create_replay, ReplaySettings)
        registries.models.register("cnc_anomaly", AnomalyModel, AnomalySettings)
        registries.tools.register(
            "cnc_diagnostics",
            lambda _, r: Tool(
                Diagnostics(r.data_provider, r.model), ToolSettings, lambda _: {}
            ),
            ToolSettings,
        )
        registries.tools.register(
            "cnc_history",
            lambda _, r: Tool(History(r.data_provider), ToolSettings, lambda _: {}),
            ToolSettings,
        )
