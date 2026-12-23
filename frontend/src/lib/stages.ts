import { useQuery } from '@tanstack/react-query'
import { api, type Stage } from '@/lib/api'

/** Every saved hiring flow (the company default is `default`). `stages` is the union of all flows' stages, default first, one per key:
 *  use it to label/filter across jobs. `of(flowId)` is one job's own flow; `label()` falls back to the raw key for anything unknown. */
export function useStages() {
  const flows = useQuery({ queryKey: ['flows'], queryFn: api.flows, staleTime: 60_000 }).data ?? []
  const all = new Map<string, Stage>()
  flows.forEach((f) => f.stages.forEach((s) => all.has(s.key) || all.set(s.key, s)))
  const stages = [...all.values()]
  const of = (flowId?: string | null) => flows.find((f) => f.id === (flowId || 'default'))?.stages ?? stages
  return { flows, stages, of, label: (k: string) => all.get(k)?.label ?? k, kind: (k: string) => all.get(k)?.kind }
}
