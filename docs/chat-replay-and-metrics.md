# Chat, replay, and metrics

In the bundled LB-LPBF deployment, replay controls which CSV row is current.
Chat reads that row through the diagnostic tool, and the dashboard reads the
metrics emitted by the tool. This walkthrough follows those three paths
through the running application. [LPBF deployment](../examples/lpbf/config.yaml)

## Follow `POST /api/v1/invoke`

Start the deployment from the [README](../README.md), then send a new chat
request to the local API:

```bash
api=http://localhost:8000/api/v1

curl -fsS "$api/invoke" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Inspect the laser power"}'
```

The response contains `response` (the answer text) and `conversation_id`.
Send that ID in the body of the next request to continue the exchange. Use
`GET /api/v1/conversations` to list saved conversations and
`GET /api/v1/conversations/{conversation_id}/messages` to read one history.
[Conversation routes](../src/atlas/interfaces/routes/conversations.py)

The invoke route calls `runtime.conversations.invoke()`. The service loads
the history for an existing conversation, wraps the prompt and history in
an `AgentRequest`, and creates an `ExecutionContext` with a request ID,
session ID, and deadline. It calls the active agent selected at startup.
One invocation can mutate a given conversation at a time. A concurrent
invocation or deletion for the same conversation receives HTTP `409`.
[Conversation service](../src/atlas/application/conversations.py)

### Route, execute, synthesize

For `process_monitor`, the `workflow` agent runs three LangGraph nodes:

| Node | What runs | What it produces |
| --- | --- | --- |
| `route` | The LLM receives the routing prompt, allowed bundle descriptions, and chat context. | JSON with a bundle ID and a standalone `query`. Atlas checks the bundle and query before execution. |
| `execute` | Atlas looks up the tools in the selected bundle and runs them through `ToolExecutor`, which validates arguments and limits concurrency and execution time. | One `ToolResult` per configured tool. |
| `synthesize` | The LLM receives the synthesis prompt, chat context, and tool results as JSON. | Answer text returned to the conversation service. |

Each example offers `diagnostics` and `historical_comparison`. The diagnostics
bundle runs `diagnose` and `history` for current-state and anomaly questions.
Historical comparison runs `history` on its own for changes across recent
samples.

| Profile | Example history question |
| --- | --- |
| LPBF | How did measured laser power change recently? |
| MetroPT-3 | How did panel pressure change recently? |
| CNC milling | Did the active tool change in the recent samples? |

The routing call uses a JSON Schema response format to constrain the selected
bundle. By default, a tool error aborts synthesis.
An agent configured with `failure_mode: partial` sends successful evidence
and tool errors to synthesis. On success, the conversation service stores
the prompt and answer in SQLite and returns the conversation ID.
[Workflow graph](../src/atlas/reasoning/workflow.py) · [Tool execution](../src/atlas/reasoning/execution.py) ·
[Chat storage](../src/atlas/infrastructure/conversations.py)

### What the LPBF tools calculate

`diagnose` reads the provider's current `DataRecord` and calls the anomaly
model. For each signal, the model computes `command - measured` and flags an
anomaly when the absolute difference exceeds the configured threshold. For
example, a command of `100 W` and a measurement of `94.815 W` differ by
`5.185 W`, which is within the bundled `10 W` laser-power threshold. A missing
command, measurement, or threshold gives that signal `not_evaluated` status.
`history` reads up to ten recent samples from the same provider. It includes
the source filename and build time for each sample.
[Diagnostics](../examples/lpbf/tools/diagnostics.py) · [Anomaly model](../examples/lpbf/models/anomaly.py) ·
[History](../examples/lpbf/tools/history.py)

## Pin chat to a replay row

The LPBF provider reads the CSV files into `DataRecord` objects. Each record
has a source filename and a payload that includes `build_time_us` and
commanded/measured pairs for X and Y position, laser power, and scan speed.
Before a replay starts, the current record is the last one in the loaded
queue. [CSV reader](../examples/lpbf/data_provider/nist_csv.py) ·
[Replay state](../src/atlas/data/replay.py)

Start at sample 2, pause, and ask chat to diagnose the paused sample:

```bash
curl -fsS "$api/simulation/replay/start" \
  -H 'Content-Type: application/json' \
  -d '{"start_sample":2,"steps_per_second":1}'

curl -fsS -X POST "$api/simulation/replay/stop"

curl -fsS "$api/invoke" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Inspect the laser power at the current sample"}'
```

`replay` in these URLs is the provider instance name in YAML. Check the
`position` returned by `stop` to see which row was held. The provider
calculates the current position when read, using elapsed monotonic time and
`steps_per_second`, and caps it at the end of the queue. With a directory
source, each `start` reloads the files and creates a new run ID. A successful
`resume` keeps the run ID and advances from the held position at the same
speed. [LPBF provider](../examples/lpbf/data_provider/replay.py) ·
[Replay controls](../src/atlas/data/replay.py)

| Request | What to look for |
| --- | --- |
| `GET /api/v1/simulation` | `sources.replay` reports `position`, `source`, `run`, `running`, and `paused`. |
| `GET /api/v1/simulation/replay/steps?run=<run-id>&start=2&limit=10` | Returns reached steps for that run, starting at step 2. Passing an older run ID after a restart returns `409`. |
| `POST /api/v1/simulation/replay/resume` | Continues a paused replay. |

The simulation service and the tools receive the same provider instance.
The diagnostic and history tools share a snapshot captured when the first
tool reads the replay for that request. To diagnose a specific row, pause
before sending the prompt. A running replay can advance during routing,
before either tool reads it.
[Simulation routes](../src/atlas/interfaces/routes/simulation.py) ·
[Simulation service](../src/atlas/application/simulation.py)

## Trace a dashboard point back to a tool

1. `diagnose` emits `lpbf.laser_power` and `lpbf.scan_speed` when those measured
   values are present. `ToolExecutor` also emits `tool.duration_ms` for each
   tool execution.
2. With analytics enabled, the conversation service collects request metrics
   and sends them to SQLite with request and session IDs. Successful requests
   use the saved conversation ID as the metric session ID.
3. `GET /api/v1/dashboard` returns the configured widget definitions. Those
   definitions publish the metric names available through `GET /api/v1/metrics`.
   Replay position comes from `/api/v1/simulation`. Running replay moves the
   current sample, and running a diagnosis produces LPBF measurement points.

Read the latest published power points after a diagnosis:

```bash
curl -fsS "$api/metrics?name=lpbf.laser_power&limit=10"
```

Add `conversation_id` to filter by conversation, or `since` with a
timezone-aware timestamp to filter by time. The metric query returns an empty
list when analytics is disabled. [Monitoring service](../src/atlas/application/monitoring.py) ·
[Metrics API](../src/atlas/interfaces/routes/monitoring.py) ·
[Analytics storage](../src/atlas/infrastructure/analytics.py)

## Read request errors

| Response | Meaning in this flow |
| --- | --- |
| `404` | The conversation or replay source is missing, or the requested metric is outside the dashboard's published set. |
| `409` | The conversation is busy, or a step request refers to a replay run that has been replaced. |
| `422` | A request field failed validation, or the requested replay start position is outside the loaded queue. |
| `502` | The agent failed to produce an answer, for example after a tool failure in `abort` mode. |
| `504` | Response generation timed out. |
