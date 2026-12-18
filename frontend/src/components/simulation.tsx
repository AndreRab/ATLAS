import { useEffect, useState } from "react"
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import ky from "ky"

import { backendUrl } from "@/agent/agent"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

type Replay = {
  source: string; sources: string[]; samples: number; position: number; running: boolean
  run: string | null; start_sample: number; steps_per_second: number; paused: boolean
}
type Sources = { live_provider: string | null; completion_provider: string | null; sources: Record<string, Replay> }
type Step = { step: number; record: { source_id: string; payload: Record<string, unknown> } }

const endpoint = `${backendUrl}/api/v1/simulation`
const pageSize = 50

function StepLog({ url, run, replay }: { url: string; run: string; replay: Replay }) {
  const query = useInfiniteQuery({
    queryKey: ["simulation-steps", url, run],
    staleTime: Infinity,
    initialPageParam: replay.start_sample,
    queryFn: ({ signal, pageParam }) => ky.get(`${url}/steps`, {
      signal, searchParams: { run, start: pageParam, limit: pageSize },
    }).json<Step[]>(),
    getNextPageParam: (lastPage, _pages, start) => {
      const next = start + lastPage.length
      return next <= replay.position ? next : undefined
    },
  })
  const { fetchNextPage, hasNextPage, isError, isFetching } = query
  useEffect(() => {
    if (hasNextPage && !isFetching && !isError) void fetchNextPage({ cancelRefetch: false })
  }, [fetchNextPage, hasNextPage, isError, isFetching])
  const steps = query.data?.pages.flat() ?? []
  return <section className="space-y-3 border-t pt-4">
    <h4 className="font-semibold">Replay steps</h4>
    {isError && <div className="flex items-center gap-2">
      <p role="alert" className="text-sm text-destructive">Could not load replay steps.</p>
      <Button size="sm" variant="outline" onClick={() => {
        if (steps.length) void fetchNextPage()
        else void query.refetch()
      }}>Retry</Button>
    </div>}
    {steps.map(step => <details key={step.step} className="rounded-md border p-2 text-sm">
      <summary className="cursor-pointer">Step {step.step} · {step.record.source_id}</summary>
      <pre className="mt-2 overflow-x-auto rounded bg-muted p-2 text-xs">{JSON.stringify(step.record.payload, null, 2)}</pre>
    </details>)}
    {isFetching && <p role="status" className="text-sm text-muted-foreground">Loading steps…</p>}
  </section>
}

function ReplayControls({ id, replay }: { id: string; replay: Replay }) {
  const [start, setStart] = useState("1")
  const [rate, setRate] = useState(String(replay.steps_per_second))
  const url = `${endpoint}/${encodeURIComponent(id)}`
  const cache = useQueryClient()
  const command = useMutation({
    mutationFn: async (action: "start" | "stop" | "resume") => {
      const body = action === "start" ? {
        start_sample: Number(start),
        steps_per_second: Number(rate),
      } : undefined
      const response = await ky.post(`${url}/${action}`, { json: body, throwHttpErrors: false })
      if (!response.ok) {
        const error = await response.json<{ detail?: unknown }>()
        throw new Error(typeof error.detail === "string" ? error.detail : "Check the replay settings and CSV files.")
      }
    },
    onSuccess: () => cache.invalidateQueries({ queryKey: ["simulation"] }),
  })
  const valid = Number.isInteger(Number(start)) && Number(start) >= 1
    && Number(rate) >= 0.1 && Number(rate) <= 60

  return <section className="min-w-0 space-y-4 rounded-xl border bg-card p-5">
    <div>
      <h3 className="font-semibold">{replay.source}</h3>
      <p className="text-sm text-muted-foreground">{replay.samples} steps · {replay.steps_per_second} steps/s</p>
      {replay.sources.length > 1 && <p className="break-words text-sm text-muted-foreground">
        Queue: {replay.sources.join(" → ")}
      </p>}
    </div>
    <p role="status" className="text-sm">
      {replay.running ? "Running" : replay.paused ? "Paused" : replay.run ? "Completed" : "Ready"} · Step {replay.position} of {replay.samples}
    </p>
    <progress className="block h-2 w-full accent-sky-600" aria-label="Replay position" value={replay.position} max={replay.samples} />
    <form className="space-y-4" onSubmit={event => {
      event.preventDefault()
      if (valid) command.mutate("start")
    }}>
      <label className="block space-y-2 text-sm font-medium">
        <span>Start at step</span>
        <Input type="number" min={1} step={1} required value={start}
          onChange={event => setStart(event.target.value)} />
      </label>
      <label className="block space-y-2 text-sm font-medium">
        <span>Steps per second</span>
        <Input type="number" min={0.1} max={60} step="any" required value={rate}
          onChange={event => setRate(event.target.value)} />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant={replay.paused ? "outline" : "default"} disabled={!valid || command.isPending}>
          {replay.running || replay.paused ? "Restart replay" : "Start replay"}
        </Button>
        {replay.running && <Button type="button" variant="outline" disabled={command.isPending}
          onClick={() => command.mutate("stop")}>Stop replay</Button>}
        {replay.paused && <Button type="button" disabled={command.isPending}
          onClick={() => command.mutate("resume")}>Continue</Button>}
      </div>
      {command.isError && <p role="alert" className="text-sm text-destructive">{command.error.message}</p>}
    </form>
    {replay.run && <StepLog key={replay.run} url={url} run={replay.run} replay={replay} />}
  </section>
}

export function Simulation() {
  const [mode, setMode] = useState<"simulation" | "live">()
  const query = useQuery({
    queryKey: ["simulation"],
    queryFn: ({ signal }) => ky.get(endpoint, { signal }).json<Sources>(),
    refetchInterval: 500,
  })
  const selectedMode = mode ?? (query.data?.live_provider ? "live" : "simulation")
  const sources = Object.entries(query.data?.sources ?? {})

  return <div className="space-y-4 p-4">
    <label className="flex flex-wrap items-center gap-2 text-sm font-medium">
      Data mode
      <select className="rounded-md border bg-background p-2" value={selectedMode}
        onChange={event => setMode(event.target.value === "live" ? "live" : "simulation")}>
        <option value="simulation">Simulation</option>
        <option value="live">Live connection</option>
      </select>
    </label>
    {query.isPending && <p role="status">Loading data sources…</p>}
    {query.isError && <p role="alert">Could not load data sources.</p>}
    {query.data && <p className="text-sm text-muted-foreground">
      Completion provider: {query.data.completion_provider === "fixture" ? "Offline fixture" : query.data.completion_provider ?? "None"}
    </p>}
    {query.data && (selectedMode === "simulation" ? <>
      {sources.length > 0 ? <>
        <p className="text-sm text-muted-foreground">Start replay, then send a chat diagnosis to inspect the current sample and record dashboard metrics.</p>
        {sources.map(([id, replay]) => <ReplayControls key={id} id={id} replay={replay} />)}
      </> : <p className="text-sm text-muted-foreground">This deployment has no replay source.</p>}
    </> : <p role="status" className="text-sm text-muted-foreground">
      {query.data.live_provider
        ? `Configured live source: ${query.data.live_provider}`
        : "No live source is configured for this deployment. Chat continues to use its configured demo source."}
    </p>)}
  </div>
}
