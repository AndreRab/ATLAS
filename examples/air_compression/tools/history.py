from atlas.core.contracts import BaseDataProvider, ToolResult
from examples.air_compression.schema import SCHEMA


class History:
    def __init__(self, provider: BaseDataProvider | None) -> None:
        if provider is None or provider.get_schema().schema_id != SCHEMA.schema_id:
            raise ValueError("MetroPT-3 history requires a MetroPT-3 provider")
        self.provider = provider

    async def execute(self, context, arguments):
        records = await context.get_history(self.provider, 10)
        return ToolResult(
            status="ok",
            payload=[
                {"timestamp": record.timestamp.isoformat(), **record.payload}
                for record in records
            ],
        )
