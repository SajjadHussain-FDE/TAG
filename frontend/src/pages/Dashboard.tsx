import { useState } from 'react'
import { Link } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Download, RefreshCw } from 'lucide-react'
import { buttonClass, Bar, Choice, downloadCsv, Empty, Mock, PageHeader, Panel, Query, Status, TextLink, useRole, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { getDashboard, getTeamBoard, setJdOwner, type Dashboard as Data, type JdStatus } from '@/services'

const BAND_COLORS = ['#1a9662', '#2266be', '#e09522', '#c53e45']

/** Every teammate's jobs, for Managers: open one, or assign it to someone else. */
function TeamPanel() {
  const qc = useQueryClient()
  const board = useQuery({ queryKey: ['team-board'], queryFn: getTeamBoard })
  const assign = useMutation({
    mutationFn: ({ id, ownerId }: { id: string; ownerId: string }) => setJdOwner(id, ownerId),
    onSuccess: (j) => { toast.success(`${j.id} assigned to ${j.recruiter}`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Panel title="Team" className="mb-4">
      <Query query={board}>
        {(d) => {
          const people = d.members.filter((m) => m.active)
          const groups = [
            ...(d.unassigned.length ? [{ id: '', name: 'Unassigned', active: true, jds: d.unassigned }] : []),
            ...d.members,
          ]
          return groups.map((g) => (
            <section key={g.id} className="grid gap-1">
              <h3 className="text-sm font-semibold">{g.name}{!g.active && ' (deactivated)'} <span className="font-normal text-muted-foreground">· {g.jds.length} JD(s)</span></h3>
              {g.jds.length > 0 && (
                <Table>
                  <TableHeader><TableRow>
                    <TableHead>JD</TableHead><TableHead>Role</TableHead><TableHead>Stage</TableHead><TableHead>Resumes</TableHead><TableHead>Last worked</TableHead><TableHead>Assigned to</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>{g.jds.map((j) => (
                    <TableRow key={j.id}>
                      <TableCell><TextLink to={`/jds/${j.id}`}>{j.id}</TextLink></TableCell>
                      <TableCell>{j.title}<div className="text-xs text-muted-foreground">{j.customer}</div></TableCell>
                      <TableCell><Status value={j.stage ?? j.status} /></TableCell>
                      <TableCell>{j.evaluated} evaluated • {j.shortlisted} shortlisted</TableCell>
                      <TableCell>{j.lastWorked ? `${j.lastWorked.name}, ${when(j.lastWorked.at)}` : '—'}</TableCell>
                      <TableCell>
                        <select aria-label={`Assign ${j.id}`} disabled={assign.isPending} value={people.some((p) => p.id === j.ownerId) ? j.ownerId : ''}
                          onChange={(e) => e.target.value && assign.mutate({ id: j.id, ownerId: e.target.value })}
                          className="h-8 rounded-lg border border-input bg-card px-2 text-sm">
                          {!people.some((p) => p.id === j.ownerId) && <option value="">Choose…</option>}
                          {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                        </select>
                      </TableCell>
                    </TableRow>
                  ))}</TableBody>
                </Table>
              )}
            </section>
          ))
        }}
      </Query>
    </Panel>
  )
}

export default function Dashboard() {
  const [f, setF] = useState({ days: '', customer: '', status: '' })
  const { canExport, isManager } = useRole()
  const query = useQuery({
    queryKey: ['dashboard', f], placeholderData: keepPreviousData,
    queryFn: () => getDashboard({ days: Number(f.days) || 0, customer: f.customer, status: f.status as JdStatus | '' }),
  })
  const exportCsv = (d: Data) => downloadCsv('mock-recruitment-metrics.csv', [
    ['Metric', 'Value'], ['Active JDs', d.kpis.activeJds], ['Resumes processed', d.kpis.resumesProcessed], ['Above 85%', d.kpis.above85],
    ['Pending approvals', d.kpis.pendingApprovals], ...d.distribution.map((b) => [`Matches ${b.band}`, b.count]),
  ])
  return (
    <>
      <PageHeader title="Recruitment overview" sub={<>Welcome back. Here is your team's activity. <Mock>Mock data</Mock></>}
        actions={<>
          <Button variant="outline" onClick={() => query.refetch()} disabled={query.isFetching}><RefreshCw /> Refresh</Button>
          {canExport && <Button variant="outline" disabled={!query.data} onClick={() => query.data && exportCsv(query.data)}><Download /> Export metrics</Button>}
        </>} />
      {isManager && <TeamPanel />}
      <Query query={query} isEmpty={(d) => !d.kpis.activeJds} empty={
        <Empty text="No recruitment activity yet.">
          <Link to="/jds/new" className={buttonClass()}>Create JD</Link>
          <Link to="/resumes?tab=upload" className={buttonClass({ variant: 'outline' })}>Upload resumes</Link>
        </Empty>
      }>
        {(d) => (
          <div className="grid gap-4">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              {([
                ['Active JDs', d.kpis.activeJds, '/jds?status=open', '#2266be'],
                ['Resumes processed', d.kpis.resumesProcessed, '/resumes', '#2aa7bc'],
                ['Above 85%', d.kpis.above85, '/matching/JD-1042', '#1a9662'],
                ['Pending approvals', d.kpis.pendingApprovals, '/approvals?status=Pending', '#e09522'],
              ] as const).map(([label, value, to, color]) => (
                <Link key={label} to={to} className="rounded-xl focus-visible:outline-2">
                  <Card className="gap-2 p-4 hover:ring-primary/40">
                    <span className="text-xs font-semibold text-muted-foreground">{label}</span>
                    <span className="text-3xl font-bold" style={{ color }}>{value.toLocaleString('en-US')}</span>
                  </Card>
                </Link>
              ))}
            </div>
            <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
              <Panel title="Candidate match distribution">
                {d.distribution.map((b, i) => (
                  <Bar key={b.band} label={b.band} value={b.count} max={Math.max(...d.distribution.map((x) => x.count))} text={String(b.count)} color={BAND_COLORS[i]} />
                ))}
              </Panel>
              <Panel title="My work queue">
                {d.queue.length === 0 && <p className="text-sm text-muted-foreground">Nothing assigned to you.</p>}
                <ul className="grid gap-2 text-sm">{d.queue.map((q) => <li key={q.label}>• <TextLink to={q.to}>{q.label}</TextLink></li>)}</ul>
              </Panel>
            </div>
            <Panel title="Recent activity">
              <div className="flex flex-wrap gap-3">
                <Choice label="Date range" value={f.days} onChange={(days) => setF({ ...f, days })} all="Any time"
                  options={[{ value: '1', label: 'Last 24 hours' }, { value: '7', label: 'Last 7 days' }, { value: '30', label: 'Last 30 days' }]} />
                <Choice label="Customer" value={f.customer} onChange={(customer) => setF({ ...f, customer })} all="All customers" options={d.customers} />
                <Choice label="JD status" value={f.status} onChange={(status) => setF({ ...f, status })} all="Any status" options={['Key skills', 'Resumes uploaded', 'Ranked', 'Formatted', 'Closed']} />
              </div>
              {d.activity.length === 0 ? <p className="text-sm text-muted-foreground">No activity matches these filters.</p> : (
                <Table>
                  <TableHeader><TableRow>
                    <TableHead>JD</TableHead><TableHead>Role</TableHead><TableHead>Processed</TableHead><TableHead>Updated</TableHead><TableHead>Status</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>{d.activity.map((a) => (
                    <TableRow key={a.jdId}>
                      <TableCell><TextLink to={`/jds/${a.jdId}`}>{a.jdId}</TextLink></TableCell>
                      <TableCell>{a.title}</TableCell>
                      <TableCell>{a.evaluated} resumes evaluated • {a.shortlisted} shortlisted</TableCell>
                      <TableCell>{when(a.updatedAt)}</TableCell>
                      <TableCell><Status value={a.status} /></TableCell>
                    </TableRow>
                  ))}</TableBody>
                </Table>
              )}
            </Panel>
          </div>
        )}
      </Query>
    </>
  )
}
