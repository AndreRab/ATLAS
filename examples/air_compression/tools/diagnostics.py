from atlas.core.contracts import (
    BaseDataProvider,
    BaseDomainModel,
    DataRecord,
    ToolResult,
)
from examples.air_compression.schema import SCHEMA


class Snapshot:
    def __init__(
        self, provider: BaseDataProvider | None, model: BaseDomainModel | None = None
    ) -> None:
        if provider is None or provider.get_schema().schema_id != SCHEMA.schema_id:
            raise ValueError("MetroPT-3 snapshot requires a MetroPT-3 provider")
        self.provider = provider
        self.model = model

    def sample_payload(self, record: DataRecord) -> dict:
        return {"record": record.model_dump(mode="json"), "units": SCHEMA.units}

    async def execute(self, context, arguments):
        record = await context.get_current_state(self.provider)
        payload = self.sample_payload(record)
        if self.model is not None:
            result = await self.model.predict(record)
            if result.status == "error":
                return ToolResult(status="error", error=result.error)
            payload["diagnostics"] = result.payload
            context.metric("metropt3.anomaly", int(result.payload["status"] == "anomaly"))
            forest = result.payload.get("isolation_forest")
            if forest and "score" in forest:
                context.metric("metropt3.isolation_score", forest["score"])
        for key in ("loaded_seconds", "TP3", "Motor_current"):
            value = record.payload[key]
            if value is not None:
                context.metric(f"metropt3.{key}", value, SCHEMA.units[key])
        return ToolResult(status="ok", payload=payload)


class Diagnostics(Snapshot):
    def __init__(
        self, provider: BaseDataProvider | None, model: BaseDomainModel | None
    ) -> None:
        if model is None:
            raise ValueError("MetroPT-3 diagnostics requires an anomaly model")
        super().__init__(provider, model)

    def sample_payload(self, record: DataRecord) -> dict:
        return {
            "source": record.source_id,
            "timestamp": record.timestamp.isoformat(),
            "sample": record.payload,
            "units": SCHEMA.units,
        }
