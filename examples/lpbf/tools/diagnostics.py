from atlas.core.contracts import BaseDataProvider, BaseDomainModel, ToolResult
from examples.lpbf.schema import SCHEMA, SIGNALS


class Diagnostics:
    def __init__(
        self, provider: BaseDataProvider | None, model: BaseDomainModel | None
    ) -> None:
        self.provider = provider
        self.model = model
        if (
            self.provider is None
            or self.provider.get_schema().schema_id != SCHEMA.schema_id
        ):
            raise ValueError("LPBF diagnostics requires a NIST replay provider")
        if self.model is None:
            raise ValueError("LPBF diagnostics requires an anomaly model")

    async def execute(self, context, arguments):
        record = await context.get_current_state(self.provider)
        result = await self.model.predict(record)
        for key in ("laser_power", "scan_speed"):
            pair = record.payload[key]
            if pair["measured"] is not None:
                context.metric(
                    f"lpbf.{key}",
                    pair["measured"],
                    SIGNALS[key],
                    {"source": record.source_id},
                )
        return ToolResult(
            status=result.status,
            payload={
                "source": record.source_id,
                "sample": record.payload,
                "diagnostics": result.payload,
            },
            error=result.error,
        )
