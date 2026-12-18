"""Validated, bounded execution of configured tool bundles."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from time import perf_counter

from pydantic import JsonValue, TypeAdapter, ValidationError

from atlas.core.contracts import ExecutionContext, ToolResult
from atlas.core.tools import Tool


class SyncTool:
    """Adapt blocking implementations while retaining the concurrency slot until they exit."""

    def __init__(self, execute: Callable[..., object]) -> None:
        self.execute_sync = execute

    async def execute(self, context, arguments):
        payload = await asyncio.to_thread(self.execute_sync, **arguments)
        return ToolResult(
            status="ok",
            payload=TypeAdapter(JsonValue).validate_python(
                TypeAdapter(object).dump_python(payload, mode="json")
            ),
        )


class ToolExecutor:
    def __init__(self, parallelism: int, timeout: float) -> None:
        self.slots = asyncio.Semaphore(parallelism)
        self.timeout = timeout
        self.pending: set[asyncio.Task] = set()

    async def execute(
        self, tool_id: str, tool: Tool, query: str, context: ExecutionContext
    ):
        status = "error"
        started = perf_counter()
        context.metric("tool.started", 1, tags={"tool": tool_id})
        try:
            arguments = tool.arguments.model_validate(
                tool.workflow_arguments(query)
            ).model_dump()
            timeout = self.timeout
            if context.deadline is not None:
                timeout = min(
                    timeout, (context.deadline - datetime.now(UTC)).total_seconds()
                )
            if timeout <= 0:
                raise TimeoutError
            async with asyncio.timeout(timeout):
                await self.slots.acquire()
                try:
                    task = asyncio.create_task(
                        tool.execute_with.execute(context, arguments)
                    )
                except BaseException:
                    self.slots.release()
                    raise
                self.pending.add(task)
                task.add_done_callback(self._release)
                try:
                    result = await asyncio.shield(task)
                except asyncio.CancelledError:
                    if not isinstance(tool.execute_with, SyncTool):
                        task.cancel()
                    raise
            status = result.status
            return result
        except ValidationError:
            return ToolResult(status="error", error="Invalid tool arguments or result")
        except TimeoutError:
            return ToolResult(status="error", error="Tool timed out")
        except Exception:
            return ToolResult(status="error", error="Tool execution failed")
        finally:
            context.metric(
                "tool.executions", 1, tags={"tool": tool_id, "status": status}
            )
            context.metric(
                "tool.duration_ms",
                (perf_counter() - started) * 1000,
                "ms",
                {"tool": tool_id, "status": status},
            )

    def _release(self, task: asyncio.Task) -> None:
        self.pending.discard(task)
        self.slots.release()
        if not task.cancelled():
            task.exception()

    async def close(self) -> None:
        await asyncio.gather(*self.pending, return_exceptions=True)
