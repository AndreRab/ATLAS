"""Register the CNC milling replay deployment."""

from pydantic import BaseModel, ConfigDict

from atlas.core.contracts import AgentRequest, AgentResponse, ExecutionContext
from atlas.core.plugins import Registries

from .data_provider.replay import ReplaySettings, create_replay


class ReplayAgentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReplayAgent:
    async def run(
        self, request: AgentRequest, context: ExecutionContext
    ) -> AgentResponse:
        return AgentResponse(
            answer="Open Dashboard → Simulation to start or resume the CNC milling replay."
        )


class CNCMillingPlugin:
    def register(self, registries: Registries) -> None:
        registries.providers.register("cnc_csv", create_replay, ReplaySettings)
        registries.agents.register(
            "cnc_replay", lambda settings, resources: ReplayAgent(), ReplayAgentSettings
        )
