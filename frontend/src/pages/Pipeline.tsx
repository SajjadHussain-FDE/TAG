import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { Card } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api, fmtWhen } from '@/lib/api'

const ALL = '__all__'
const tone = { active: 'border-t-sky-400', won: 'border-t-green-500', lost: 'border-t-red-400' } as const

export default function Pipeline() {
  const [sp, setSp] = useSearchParams()
  const job = sp.get('job') ?? ''
  const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api.jobs({ limit: 100 }) }).data?.items ?? []
  const board = useQuery({ queryKey: ['pipeline', job], queryFn: () => api.pipeline(job || undefined) }).data
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-semibold">Pipeline</h1>
        <Select value={job || ALL} onValueChange={(v) => setSp(v && v !== ALL ? { job: v } : {})}>
          <SelectTrigger className="w-64" aria-label="Filter by job"><SelectValue>{job ? jobs.find((j) => j.id === job)?.title : 'All jobs'}</SelectValue></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All jobs</SelectItem>
            {jobs.map((j) => <SelectItem key={j.id} value={j.id}>{j.title}</SelectItem>)}
          </SelectContent>
        </Select>
        {board?.truncated && <span className="text-xs text-muted-foreground">Showing the 500 most recently moved candidates.</span>}
      </div>
      <div className="flex gap-3 overflow-x-auto pb-2">
        {board?.stages.map((s) => (
          <div key={s.key} className="w-64 shrink-0">
            <div className="mb-2 flex items-center justify-between text-sm font-medium"><span>{s.label}</span><span className="text-muted-foreground">{s.count}</span></div>
            <div className="flex flex-col gap-2">
              {s.candidates.map((c) => (
                <Link key={c.id} to={`/candidates/${c.id}`}>
                  <Card className={`border-t-2 p-3 text-sm hover:bg-muted/40 ${tone[s.kind]}`}>
                    <div className="font-medium">{c.name}</div>
                    <div className="text-xs text-muted-foreground">{c.role}</div>
                    {c.stage_changed_at && <div className="text-xs text-muted-foreground">since {fmtWhen(c.stage_changed_at)}</div>}
                  </Card>
                </Link>
              ))}
              {s.candidates.length === 0 && <div className="rounded-md border border-dashed p-3 text-xs text-muted-foreground">Nobody here</div>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
