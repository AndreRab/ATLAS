"""Register the LPBF components."""

from pydantic import BaseModel, ConfigDict

from atlas.core.tools import Tool
from examples.lpbf.data_provider.replay import LPBFReplayProvider, ReplaySettings
from examples.lpbf.models.anomaly import AnomalyModel, AnomalySettings
from examples.lpbf.tools.diagnostics import Diagnostics
from examples.lpbf.tools.history import History


class ToolSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LPBFPlugin:
    def register(self, registries) -> None:
        registries.providers.register("nist_csv", LPBFReplayProvider, ReplaySettings)
        registries.models.register("lpbf_anomaly", AnomalyModel, AnomalySettings)
        registries.tools.register(
            "lpbf_diagnostics",
            lambda _, r: Tool(
                Diagnostics(r.data_provider, r.model),
                ToolSettings,
                lambda _: {},
            ),
            ToolSettings,
        )
        registries.tools.register(
            "lpbf_history",
            lambda _, r: Tool(
                History(r.data_provider),
                ToolSettings,
                lambda _: {},
            ),
            ToolSettings,
        )
