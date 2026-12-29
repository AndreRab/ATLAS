from atlas.core.contracts import BaseDataProvider, ToolResult


class History:
    def __init__(self, provider: BaseDataProvider | None) -> None:
        self.provider = provider
        if self.provider is None:
            raise ValueError("LPBF history requires a replay provider")

    async def execute(self, context, arguments):
        records = await context.get_history(self.provider, 10)
        return ToolResult(
            status="ok",
            payload=[
                {"source": record.source_id, **record.payload} for record in records
            ],
        )
