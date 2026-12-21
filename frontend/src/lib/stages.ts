import { useQuery } from '@tanstack/react-query'
import { api, type Stage } from '@/lib/api'

/** The company's pipeline stages (editable by an admin). `label()` falls back to the raw key for anything unknown. */
export function useStages() {
  const stages: Stage[] = useQuery({ queryKey: ['workflow'], queryFn: api.workflow, staleTime: 60_000 }).data?.stages ?? []
  return { stages, label: (k: string) => stages.find((s) => s.key === k)?.label ?? k, kind: (k: string) => stages.find((s) => s.key === k)?.kind }
}
