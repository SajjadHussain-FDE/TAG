import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { useStages } from '@/lib/stages'

export default function Dashboard() {
  const { stages } = useStages()
  const d = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard }).data
  if (!d) return <p className="text-sm text-muted-foreground">Loading…</p>
  const pending = [
    { label: 'Overdue tasks', n: d.pending.overdue_tasks, to: '/tasks?overdue=1', bad: true },
    { label: 'Tasks due in 2 days', n: d.pending.tasks_due_soon, to: '/tasks', bad: false },
    { label: 'Interviews awaiting an outcome', n: d.pending.interviews_awaiting_feedback, to: '/interviews', bad: true },
    { label: 'Unassigned candidates', n: d.pending.unassigned_candidates, to: '/candidates', bad: false },
  ]
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <h1 className="text-xl font-semibold">Dashboard</h1>

      <section>
        <h2 className="mb-2 font-medium">Needs your attention</h2>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {pending.map((p) => (
            <Link key={p.label} to={p.to}>
              <Card className="p-4 hover:bg-muted/40">
                <div className={`text-2xl font-semibold ${p.bad && p.n ? 'text-red-600' : ''}`}>{p.n}</div>
                <div className="text-sm text-muted-foreground">{p.label}</div>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-medium">Candidates <span className="text-sm font-normal text-muted-foreground">({d.candidates.total})</span></h2>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {stages.map((s) => (
            <Link key={s.key} to={`/candidates?status=${s.key}`}>
              <Card className="p-3 hover:bg-muted/40">
                <div className="text-xl font-semibold">{d.candidates.by_stage[s.key] ?? 0}</div>
                <div className="text-xs text-muted-foreground">{s.label}</div>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-medium">Job progress</h2>
        {d.jobs.length === 0 && <p className="text-sm text-muted-foreground">No open jobs.</p>}
        <div className="grid gap-3 md:grid-cols-2">
          {d.jobs.map((j) => (
            <Card key={j.id}>
              <CardHeader><CardTitle><Link className="hover:underline" to={`/pipeline?job=${j.id}`}>{j.title}</Link> <span className="text-sm font-normal text-muted-foreground">{j.client_name}</span></CardTitle></CardHeader>
              <CardContent className="flex flex-wrap gap-1">
                {j.total === 0 && <span className="text-sm text-muted-foreground">No candidates yet</span>}
                {stages.filter((s) => j.by_stage[s.key]).map((s) => <Badge key={s.key} variant="secondary">{s.label}: {j.by_stage[s.key]}</Badge>)}
              </CardContent>
            </Card>
          ))}
        </div>
      </section>
    </div>
  )
}
