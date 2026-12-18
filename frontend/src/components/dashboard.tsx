import { useEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import ky from "ky"

import { backendUrl } from "@/agent/agent"

type Widget = {
  id: string
  type: "line_chart" | "bar_chart" | "counter" | "table"
  metric: string
  title: string
  unit: string | null
}
type Point = { id: number; timestamp: string; value: number; unit: string | null }
type Specification = { title: string; widgets: Widget[] }

function LineChart({ points, label }: { points: Point[]; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    const context = canvas?.getContext("2d")
    if (!canvas || !context) return
    const values = points.map(point => point.value)
    const minimum = Math.min(...values)
    const span = Math.max(...values) - minimum
    context.clearRect(0, 0, canvas.width, canvas.height)
    context.strokeStyle = getComputedStyle(canvas).color
    context.fillStyle = context.strokeStyle
    context.lineWidth = 3
    context.beginPath()
    for (const [index, value] of values.entries()) {
      const x = 8 + index * (canvas.width - 16) / Math.max(1, values.length - 1)
      const y = canvas.height - 8 - (value - minimum) * (canvas.height - 16) / span
      if (index === 0) context.moveTo(x, y)
      else context.lineTo(x, y)
    }
    context.stroke()
  }, [points])
  return <canvas ref={ref} width={600} height={120} className="h-28 w-full text-sky-600" role="img" aria-label={label} />
}

const format = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 3 })
const formatTime = (timestamp: string) => new Date(timestamp).toLocaleString(undefined, {
  dateStyle: "short", timeStyle: "medium",
})
const metricLimit = 500

function MetricWidget({ widget, hours }: { widget: Widget; hours: number }) {
  const query = useQuery({
    queryKey: ["metrics", widget.metric, hours],
    queryFn: ({ signal }) => ky.get(`${backendUrl}/api/v1/metrics`, {
      signal, searchParams: {
        name: widget.metric,
        since: new Date(Date.now() - hours * 3_600_000).toISOString(),
        limit: metricLimit,
      },
    }).json<Point[]>(),
    refetchInterval: 3000,
  })
  const points = query.data ?? []
  const unit = widget.unit ?? points.at(-1)?.unit
  const label = unit ? `${widget.title} (${unit})` : widget.title
  const latest = points.at(-1)
  const recent = points.slice(-10).reverse()
  const maximum = Math.max(...recent.map(point => Math.abs(point.value)), Number.EPSILON)
  const varies = points.some(point => point.value !== latest?.value)
  return <section className="rounded-xl border bg-card p-4">
    <h3 className="mb-2 font-semibold">{label}</h3>
    {query.isPending && <p role="status">Loading measurements…</p>}
    {query.isError && <p role="alert">Could not load measurements.</p>}
    {query.isSuccess && points.length === 0 && <p className="text-sm text-muted-foreground">No measurements in this range.</p>}
    {latest && <>
      {widget.type === "line_chart" && <>
        <p className="text-3xl font-semibold tabular-nums">
          {format(latest.value)} {unit && <span className="text-base font-normal text-muted-foreground">{unit}</span>}
        </p>
        <p className="mt-1 text-sm text-muted-foreground">Last recorded {formatTime(latest.timestamp)}</p>
        {varies ? <div className="mt-4">
          <LineChart points={points} label={label} />
          <p className="text-xs text-muted-foreground">
            Range {format(Math.min(...points.map(point => point.value)))}–{format(Math.max(...points.map(point => point.value)))} {unit}
          </p>
        </div> : <p className="mt-3 text-sm text-muted-foreground">
          {points.length === 1 ? "One recorded reading" : `Same value across ${points.length} recorded readings`}
        </p>}
      </>}
      {widget.type === "bar_chart" && <ul aria-label={label} className="space-y-3">
        {recent.map(point => <li key={point.id} className="space-y-1 text-sm">
          <div className="flex flex-wrap justify-between gap-x-2">
            <time className="text-muted-foreground" dateTime={point.timestamp}>{formatTime(point.timestamp)}</time>
            <span className="tabular-nums">{format(point.value)} {unit}</span>
          </div>
          <div aria-hidden="true" className="h-1.5 rounded-full bg-muted">
            <div className="h-full rounded-full bg-sky-600" style={{ width: `${Math.abs(point.value) / maximum * 100}%` }} />
          </div>
        </li>)}
      </ul>}
      {widget.type === "counter" && <>
        <p className="text-3xl tabular-nums">{format(points.reduce((sum, point) => sum + point.value, 0))}</p>
        <p className="mt-1 text-sm text-muted-foreground">
          {points.length === metricLimit ? `Sum of the latest ${metricLimit} records` : "Total for the selected time range"}
        </p>
      </>}
      {widget.type === "table" && <table className="w-full text-sm">
        <thead><tr className="text-left"><th scope="col">Time</th><th scope="col">Value</th></tr></thead>
        <tbody>{points.slice(-20).reverse().map(point => <tr key={point.id}>
          <td>{new Date(point.timestamp).toLocaleString()}</td><td>{format(point.value)}</td>
        </tr>)}</tbody>
      </table>}
    </>}
  </section>
}

export function Dashboard() {
  const [hours, setHours] = useState(24)
  const query = useQuery({
    queryKey: ["dashboard"],
    queryFn: ({ signal }) => ky.get(`${backendUrl}/api/v1/dashboard`, { signal }).json<Specification>(),
  })
  return <div className="h-full overflow-y-auto" aria-label="Dashboard">
    {query.isPending && <p className="p-4" role="status">Loading dashboard…</p>}
    {query.isError && <p className="p-4" role="alert">Could not load the dashboard.</p>}
    {query.data && query.data.widgets.length > 0 && <div className="space-y-4 p-4">
      <h2 className="text-lg font-semibold">{query.data.title}</h2>
      <p className="text-sm text-muted-foreground">Run a diagnosis in chat to record new measurements and execution metrics.</p>
      <label className="flex items-center gap-2 text-sm">
        Time range
        <select className="rounded border bg-background p-1" value={hours} onChange={event => setHours(Number(event.target.value))}>
          <option value={1}>Last hour</option>
          <option value={24}>Last 24 hours</option>
          <option value={168}>Last 7 days</option>
        </select>
      </label>
      {query.data.widgets.map(widget => <MetricWidget key={widget.id} widget={widget} hours={hours} />)}
    </div>}
    {query.data && query.data.widgets.length === 0 && <p className="p-4">No dashboard widgets configured.</p>}
  </div>
}
