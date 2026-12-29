from atlas.core.contracts import BaseDataProvider, BaseDomainModel, ToolResult
from examples.cnc_milling.schema import SCHEMA, SIGNALS


class Diagnostics:
    def __init__(
        self, provider: BaseDataProvider | None, model: BaseDomainModel | None
    ) -> None:
        if provider is None or provider.get_schema().schema_id != SCHEMA.schema_id:
            raise ValueError("CNC diagnostics requires a CNC milling provider")
        if model is None:
            raise ValueError("CNC diagnostics requires an anomaly model")
        self.provider = provider
        self.model = model

    async def execute(self, context, arguments):
        record = await context.get_current_state(self.provider)
        result = await self.model.predict(record)
        for key in ("spindle_speed", "spindle_active_power", "spindle_torque"):
            value = record.payload.get(key)
            if value is not None:
                context.metric(
                    f"cnc.{key}", value, SIGNALS[key], {"source": record.source_id}
                )
        return ToolResult(
            status=result.status,
            payload={
                "source": record.source_id,
                "timestamp": record.timestamp.isoformat(),
                "sample": record.payload,
                "diagnostics": result.payload,
            },
            error=result.error,
        )
