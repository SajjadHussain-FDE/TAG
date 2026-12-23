import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Briefcase, Calendar, Check, GitBranch, MessageSquare, Plus, TrendingUp, UserPlus, Users, X } from 'lucide-react'
import { toast } from 'sonner'
import { AddCandidateDialog } from '@/components/AddCandidateDialog'
import { StatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, fmtWhen } from '@/lib/api'
import { useCan, useAuth } from '@/lib/auth'
import { kindLabel } from '@/lib/labels'
import { useStages } from '@/lib/stages'

const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening' }
const dayKey = (d: Date) => d.toLocaleDateString('en-CA') // YYYY-MM-DD in the browser's own timezone, matching the wall-clock interview times
const daysSince = (iso: string) => Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 864e5))
const initials = (s: string) => s.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('')

export default function Dashboard() {
  const { me } = useAuth()
  const can = useCan()
  const { of, kind } = useStages()
  const [adding, setAdding] = useState(false)
  const d = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard }).data
  const people = useQuery({ queryKey: ['org', 'people'], queryFn: api.people }).data ?? []
  const name = (me?.user.name || me?.user.email || '').split(/[\s@]/)[0]

  if (!d) return <p className="text-sm text-muted-foreground">Loading…</p>
  const kindOf = (flowId: string | null, key: string) => of(flowId).find((s) => s.key === key)?.kind
  const sum = (by: Record<string, number>, flowId: string | null, kind: string) => Object.entries(by).reduce((n, [k, v]) => n + (kindOf(flowId, k) === kind ? v : 0), 0)
  const total = (k: string) => Object.entries(d.candidates.by_stage).reduce((n, [key, v]) => n + (kind(key) === k ? v : 0), 0)
  const stats = [
    { label: 'Open jobs', n: d.jobs.length, note: 'open or on hold', icon: Briefcase, to: '/jobs' },
    { label: 'Active applicants', n: total('active'), note: 'in progress', icon: Users },
    { label: 'Interviews scheduled', n: d.interviews.upcoming, note: 'upcoming', icon: Calendar, to: '/interviews' },
    { label: 'Successful hires', n: total('won'), note: 'joined', icon: TrendingUp },
  ]
  const actions = [
    { label: 'New Job', hint: 'Create a new job posting', icon: Plus, to: '/jobs', show: can('jobs.manage') },
    { label: 'New Applicant', hint: 'Add a new candidate', icon: UserPlus, onClick: () => setAdding(true), show: true },
    { label: 'Schedule Interview', hint: 'Ask TAG to set one up', icon: Calendar, onClick: () => window.dispatchEvent(new Event('tag:ask')), show: true },
    { label: 'Hiring Flows', hint: 'Design the steps clients follow', icon: GitBranch, to: '/flows', show: can('jobs.manage') },
    { label: 'Approvals', hint: 'Review what the AI proposes', icon: MessageSquare, to: '/approvals', show: !can('jobs.manage') },
  ].filter((a) => a.show).slice(0, 4)

  return (
    <div className="mx-auto max-w-[88rem]">
      <div className="mb-6 pt-3">
        <h1 className="text-3xl font-semibold">{greeting()}, {name}!</h1>
        <p className="mt-1 text-muted-foreground">Here's what's happening with your hiring pipeline today</p>
      </div>
      <div className="grid gap-6 xl:grid-cols-[1fr_26rem]">
        <div className="min-w-0 space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {stats.map((s) => {
              const card = (
                <Card className="gap-2 rounded-2xl p-5 shadow-sm">
                  <div className="flex items-start justify-between"><span className="text-sm text-muted-foreground">{s.label}</span><s.icon className="size-5 text-primary/60" /></div>
                  <div className="text-4xl font-semibold">{s.n}</div>
                  <div className="text-xs text-muted-foreground">{s.note}</div>
                </Card>
              )
              return s.to ? <Link key={s.label} to={s.to} className="rounded-2xl hover:opacity-90">{card}</Link> : <div key={s.label}>{card}</div>
            })}
          </div>

          <Card className="gap-4 rounded-2xl p-6 shadow-sm">
            <h2 className="text-lg font-semibold">Quick Actions</h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {actions.map((a) => {
                const body = (
                  <>
                    <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary"><a.icon className="size-5" /></span>
                    <span className="min-w-0 text-left"><span className="block text-sm font-medium">{a.label}</span><span className="block truncate text-xs text-muted-foreground">{a.hint}</span></span>
                  </>
                )
                const cls = 'flex items-center gap-3 rounded-xl bg-primary/5 p-3 hover:bg-primary/10'
                return a.to ? <Link key={a.label} to={a.to} className={cls}>{body}</Link> : <button key={a.label} onClick={a.onClick} className={cls}>{body}</button>
              })}
            </div>
          </Card>

          <Card className="gap-4 rounded-2xl p-6 shadow-sm">
            <h2 className="text-lg font-semibold">Applicants you're tracking</h2>
            {d.applicants.length === 0 ? (
              <p className="text-sm text-muted-foreground">No applicants in progress yet. <button className="text-primary underline-offset-2 hover:underline" onClick={() => setAdding(true)}>Add the first one</button>.</p>
            ) : (
              <ul className="divide-y">
                {d.applicants.map((a) => (
                  <li key={a.id}>
                    <Link to={`/candidates/${a.id}`} className="flex items-center gap-3 py-3 hover:bg-muted/40 sm:px-2">
                      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{initials(a.name)}</span>
                      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{a.name}</span><span className="block truncate text-xs text-muted-foreground">{a.role}{a.client_name ? ` · ${a.client_name}` : ''}</span></span>
                      <span className="hidden w-36 sm:block" title={`Step ${a.step} of ${a.steps}`}>
                        <span className="mb-1 flex justify-between text-xs text-muted-foreground"><span>{a.stage_label}</span><span>{a.step}/{a.steps}</span></span>
                        <span className="block h-1.5 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary" style={{ width: `${(a.step / a.steps) * 100}%` }} /></span>
                      </span>
                      <span className="sm:hidden"><StatusBadge status={a.status} /></span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="gap-4 rounded-2xl p-6 shadow-sm">
            <h2 className="text-lg font-semibold">Open Positions</h2>
            {d.jobs.length === 0 ? <p className="text-sm text-muted-foreground">No open jobs.</p> : (
              <Table>
                <TableHeader><TableRow>
                  <TableHead>Position</TableHead><TableHead>Recruiter</TableHead><TableHead>Status</TableHead>
                  <TableHead>Applicants</TableHead><TableHead>Interviews</TableHead><TableHead>Hires</TableHead><TableHead>Days open</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {d.jobs.map((j) => (
                    <TableRow key={j.id}>
                      <TableCell><Link to={`/jobs?open=${j.id}`} className="font-medium text-primary hover:underline">{j.title}</Link><div className="text-xs text-muted-foreground">{j.client_name}</div></TableCell>
                      <TableCell>{people.find((p) => p.id === j.owner_member_id)?.name ?? '—'}</TableCell>
                      <TableCell><Badge variant="secondary" className={j.status === 'open' ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'}>{j.status === 'open' ? 'Active' : 'On hold'}</Badge></TableCell>
                      <TableCell>{j.total}</TableCell><TableCell>{j.interviews}</TableCell><TableCell>{sum(j.by_stage, j.flow_id, 'won')}</TableCell>
                      <TableCell>{daysSince(j.created_at)}d</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Card>
        </div>

        <div className="min-w-0 space-y-6">
          <Schedule week={d.interviews.week} />
          <Approvals />
        </div>
      </div>
      <AddCandidateDialog open={adding} onOpenChange={setAdding} />
    </div>
  )
}

/** The next 7 days as a strip; pick a day to see its interviews. */
function Schedule({ week }: { week: { id: string; starts_at: string; round: string; mode: string; duration_min: number; candidate_id: string; candidate_name: string; role: string }[] }) {
  const [days] = useState(() => Array.from({ length: 7 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() + i); return d }))
  const [pick, setPick] = useState(dayKey(days[0]))
  const todays = week.filter((i) => i.starts_at.slice(0, 10) === pick)
  return (
    <Card className="gap-4 rounded-2xl p-6 shadow-sm">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Calendar className="size-5 text-primary" /> Schedule</h2>
      <div className="grid grid-cols-7 gap-1 text-center" role="tablist" aria-label="Pick a day">
        {days.map((d) => {
          const k = dayKey(d), n = week.filter((i) => i.starts_at.slice(0, 10) === k).length
          return (
            <button key={k} role="tab" aria-selected={k === pick} onClick={() => setPick(k)}
              className={`rounded-xl px-1 py-2 text-xs ${k === pick ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:bg-muted'}`}>
              <span className="block">{d.toLocaleDateString('en', { weekday: 'short' })}</span>
              <span className="block text-base font-semibold">{d.getDate()}</span>
              <span className={`mx-auto mt-0.5 block size-1.5 rounded-full ${n ? (k === pick ? 'bg-primary-foreground' : 'bg-primary') : 'bg-transparent'}`} />
            </button>
          )
        })}
      </div>
      <div className="space-y-3">
        {todays.length === 0 && <p className="text-sm text-muted-foreground">No interviews this day.</p>}
        {todays.map((i) => (
          <div key={i.id} className="flex items-center gap-3 border-l-2 border-primary pl-3">
            <div className="min-w-0 flex-1">
              <Link to={`/candidates/${i.candidate_id}`} className="block truncate text-sm font-medium hover:underline">{i.round || 'Interview'} – {i.candidate_name}</Link>
              <div className="truncate text-xs text-muted-foreground">{i.starts_at.slice(11, 16)} · {i.duration_min} min{i.mode ? ` · ${i.mode}` : ''} · {i.role}</div>
            </div>
            <Badge variant="secondary" className="bg-primary/10 text-primary">Interview</Badge>
          </div>
        ))}
      </div>
    </Card>
  )
}

/** What the AI proposes, with one-click approve/reject (open Approvals to edit an email first). */
function Approvals() {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['ai-actions', 'dashboard'], queryFn: () => api.aiActions('pending', { limit: 4 }), refetchInterval: 30000 })
  const done = () => { qc.invalidateQueries({ queryKey: ['ai-actions'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }) }
  const approve = useMutation({
    mutationFn: (id: string) => api.approveAction(id),
    onSuccess: (r) => { if (r.status === 'failed') toast.error(r.error ?? 'Failed'); else toast.success('Approved'); done() }, onError: (e: Error) => toast.error(e.message),
  })
  const reject = useMutation({ mutationFn: (id: string) => api.rejectAction(id), onSuccess: () => { toast.success('Rejected'); done() }, onError: (e: Error) => toast.error(e.message) })
  return (
    <Card className="gap-4 rounded-2xl p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-lg font-semibold"><Check className="size-5 text-primary" /> Pending Approvals</h2>
        {!!data?.total && <Link to="/approvals" className="text-sm text-primary hover:underline">View all ({data.total})</Link>}
      </div>
      {data && data.items.length === 0 && <p className="text-sm text-muted-foreground">Nothing waiting for you. The AI only proposes; anything it wants to send or change shows up here first.</p>}
      <ul className="divide-y">
        {data?.items.map((a) => (
          <li key={a.id} className="flex items-center gap-3 py-3">
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{kindLabel(a.kind)}{a.candidate_name ? ` · ${a.candidate_name}` : ''}</div>
              <div className="truncate text-xs text-muted-foreground">{a.payload.subject || a.summary} · {fmtWhen(a.created_at)}</div>
            </div>
            <Button size="icon" variant="ghost" className="bg-green-100 text-green-700 hover:bg-green-200" aria-label={`Approve ${kindLabel(a.kind)}`} title="Approve as drafted" disabled={approve.isPending} onClick={() => approve.mutate(a.id)}><Check /></Button>
            <Button size="icon" variant="ghost" className="bg-red-100 text-red-700 hover:bg-red-200" aria-label={`Reject ${kindLabel(a.kind)}`} title="Reject" disabled={reject.isPending} onClick={() => reject.mutate(a.id)}><X /></Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
