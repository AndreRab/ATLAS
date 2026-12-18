"""Example-only agent implementation with a direct diagnostics path."""

from pydantic import BaseModel, ConfigDict

from atlas.core.contracts import AgentResponse


class SnapshotSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str


class SnapshotAgent:
    def __init__(self, settings: SnapshotSettings, resources) -> None:
        if settings.tool not in resources.tools:
            raise ValueError(f"Unknown snapshot tool: {settings.tool}")
        self.tool = resources.tools[settings.tool]

    async def run(self, request, context) -> AgentResponse:
        arguments = self.tool.arguments.model_validate(
            self.tool.workflow_arguments(request.query)
        ).model_dump()
        result = await self.tool.execute_with.execute(context, arguments)
        if result.status == "error":
            return AgentResponse(status="error", error=result.error)
        diagnostics = result.payload["diagnostics"]
        status = (
            "above threshold" if diagnostics["above_threshold"] else "within threshold"
        )
        return AgentResponse(
            status="ok",
            answer=f"Bearing snapshot: {diagnostics['reading']:g} mm/s, {status}.",
            evidence=[result.payload],
        )


class SnapshotPlugin:
    def register(self, registries) -> None:
        registries.agents.register("snapshot", SnapshotAgent, SnapshotSettings)
