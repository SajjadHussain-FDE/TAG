import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type Stage, type StageKind, type Visibility } from '@/lib/api'
import { useStages } from '@/lib/stages'
import { useCan } from '@/lib/auth'

export default function Org() {
  const qc = useQueryClient()
  const can = useCan()
  const admin = can('org.manage')
  const people = useQuery({ queryKey: ['org', 'people'], queryFn: api.people }).data ?? []
  const tree = useQuery({ queryKey: ['org', 'tree'], queryFn: api.orgTree }).data
  const policy = useQuery({ queryKey: ['org', 'policy'], queryFn: api.visibility }).data?.visibility_policy
  const workload = useQuery({ queryKey: ['org', 'workload'], queryFn: api.workload, enabled: can('workload.view') }).data
  const [teamName, setTeamName] = useState('')
  const { stages } = useStages()
  const name = (id: string) => people.find((p) => p.id === id)?.name ?? id
  const refresh = () => qc.invalidateQueries({ queryKey: ['org'] })
  const run = { onSuccess: refresh, onError: (e: Error) => toast.error(e.message) }

  const setPolicy = useMutation({ mutationFn: (v: Visibility) => api.setVisibility(v), ...run })
  const createTeam = useMutation({ mutationFn: api.createTeam, ...run, onSuccess: () => { setTeamName(''); refresh() } })
  const patchTeam = useMutation({ mutationFn: (v: { id: string; status: 'active' | 'archived' }) => api.patchTeam(v.id, { status: v.status }), ...run })
  const setMember = useMutation({ mutationFn: (v: { team: string; member: string; role: 'lead' | 'member' }) => api.setTeamMember(v.team, v.member, v.role), ...run })
  const dropMember = useMutation({ mutationFn: (v: { team: string; member: string }) => api.removeTeamMember(v.team, v.member), ...run })
  const reporting = useMutation({ mutationFn: (v: { member: string; managers: string[] }) => api.setReporting(v.member, v.managers), ...run })

  const managersOf = (id: string) => tree?.reporting.filter((r) => r.member_id === id).map((r) => r.manager_id) ?? []

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <h1 className="text-xl font-semibold">Organisation</h1>

      {admin && (
        <Card className="flex flex-row items-center justify-between gap-4 p-4">
          <div>
            <div className="font-medium">Who sees what</div>
            <p className="text-sm text-muted-foreground">
              Scoped: people see their own work, plus their reports' and their teams' if they are a Manager. Open: everyone sees everything.
            </p>
          </div>
          <Select value={policy} onValueChange={(v) => v && setPolicy.mutate(v as Visibility)}>
            <SelectTrigger className="w-40" aria-label="Visibility policy"><SelectValue>{policy === 'open' ? 'Open' : 'Scoped'}</SelectValue></SelectTrigger>
            <SelectContent><SelectItem value="scoped">Scoped</SelectItem><SelectItem value="open">Open</SelectItem></SelectContent>
          </Select>
        </Card>
      )}

      <section>
        <h2 className="mb-2 font-medium">Teams</h2>
        {admin && (
          <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (teamName.trim()) createTeam.mutate(teamName) }}>
            <Input className="w-64" placeholder="New team name" aria-label="New team name" value={teamName} onChange={(e) => setTeamName(e.target.value)} />
            <Button type="submit" variant="outline"><Plus /> Add team</Button>
          </form>
        )}
        <div className="grid gap-3 md:grid-cols-2">
          {tree?.teams.length === 0 && <p className="text-sm text-muted-foreground">No teams{admin ? ' yet.' : ' you belong to.'}</p>}
          {tree?.teams.map((t) => (
            <Card key={t.id} className="p-4">
              <div className="mb-2 flex items-center justify-between">
                <div className="font-medium">{t.name} {t.status === 'archived' && <Badge variant="secondary">archived</Badge>}</div>
                {admin && (
                  <Button variant="ghost" size="sm" onClick={() => patchTeam.mutate({ id: t.id, status: t.status === 'active' ? 'archived' : 'active' })}>
                    {t.status === 'active' ? 'Archive' : 'Restore'}
                  </Button>
                )}
              </div>
              <ul className="space-y-1 text-sm">
                {t.members.map((m) => (
                  <li key={m.member_id} className="flex items-center gap-2">
                    <span>{name(m.member_id)}</span>
                    {m.team_role === 'lead' && <Badge>lead</Badge>}
                    {admin && (
                      <>
                        <Button variant="ghost" size="sm" onClick={() => setMember.mutate({ team: t.id, member: m.member_id, role: m.team_role === 'lead' ? 'member' : 'lead' })}>
                          {m.team_role === 'lead' ? 'Make member' : 'Make lead'}
                        </Button>
                        <Button variant="ghost" size="icon-sm" aria-label={`Remove ${name(m.member_id)}`} onClick={() => dropMember.mutate({ team: t.id, member: m.member_id })}><X /></Button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
              {admin && t.status === 'active' && (
                <Select value="" onValueChange={(v) => v && setMember.mutate({ team: t.id, member: v, role: 'member' })}>
                  <SelectTrigger className="mt-2 w-48" aria-label={`Add to ${t.name}`}><SelectValue>Add member…</SelectValue></SelectTrigger>
                  <SelectContent>
                    {people.filter((p) => !t.members.some((m) => m.member_id === p.id)).map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              )}
            </Card>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-medium">Reporting lines</h2>
        <Card className="p-0">
          <Table>
            <TableHeader><TableRow><TableHead>Member</TableHead><TableHead>Role</TableHead><TableHead>Reports to</TableHead></TableRow></TableHeader>
            <TableBody>
              {people.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="font-medium">{p.name}</TableCell>
                  <TableCell className="capitalize">{p.role.replace('_', ' ')}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap items-center gap-1">
                      {managersOf(p.id).map((m) => (
                        <Badge key={m} variant="secondary" className="gap-1">
                          {name(m)}
                          {admin && <button aria-label={`Remove manager ${name(m)}`} onClick={() => reporting.mutate({ member: p.id, managers: managersOf(p.id).filter((x) => x !== m) })}><X className="size-3" /></button>}
                        </Badge>
                      ))}
                      {managersOf(p.id).length === 0 && <span className="text-muted-foreground">—</span>}
                      {admin && (
                        <Select value="" onValueChange={(v) => v && reporting.mutate({ member: p.id, managers: [...managersOf(p.id), v] })}>
                          <SelectTrigger className="h-7 w-36" aria-label={`Add manager for ${p.name}`}><SelectValue>Add manager…</SelectValue></SelectTrigger>
                          <SelectContent>
                            {people.filter((x) => x.id !== p.id && !managersOf(p.id).includes(x.id)).map((x) => <SelectItem key={x.id} value={x.id}>{x.name}</SelectItem>)}
                          </SelectContent>
                        </Select>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      </section>

      {admin && <WorkflowEditor />}

      {workload && (
        <section>
          <h2 className="mb-2 font-medium">Workload</h2>
          <Card className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Member</TableHead>
                  {stages.map((s) => <TableHead key={s.key}>{s.label}</TableHead>)}
                  <TableHead>Open jobs</TableHead><TableHead>Open tasks</TableHead><TableHead>Overdue</TableHead><TableHead>Actions (30d)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {workload.members.map((m) => (
                  <TableRow key={m.member_id}>
                    <TableCell className="font-medium">{m.name}</TableCell>
                    {stages.map((s) => <TableCell key={s.key}>{m.candidates[s.key] ?? 0}</TableCell>)}
                    <TableCell>{m.open_jobs}</TableCell><TableCell>{m.open_tasks}</TableCell><TableCell className={m.overdue_tasks ? 'font-medium text-red-600' : ''}>{m.overdue_tasks}</TableCell><TableCell>{m.activities_30d}</TableCell>
                  </TableRow>
                ))}
                <TableRow>
                  <TableCell className="text-muted-foreground">Unassigned</TableCell>
                  {stages.map((s) => <TableCell key={s.key}>{workload.unassigned[s.key] ?? 0}</TableCell>)}
                  <TableCell /><TableCell /><TableCell /><TableCell />
                </TableRow>
              </TableBody>
            </Table>
          </Card>
        </section>
      )}
    </div>
  )
}

const KINDS: { v: StageKind; l: string }[] = [{ v: 'active', l: 'In progress' }, { v: 'won', l: 'Won (joined)' }, { v: 'lost', l: 'Lost (rejected)' }]
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')

/** Admins edit the company's pipeline stages. Keys are fixed once saved; a stage that candidates are in can't be removed (the server says which). */
function WorkflowEditor() {
  const qc = useQueryClient()
  const saved = useStages().stages
  const [draft, setDraft] = useState<Stage[] | null>(null)
  const rows = draft ?? saved
  const isSaved = (k: string) => saved.some((s) => s.key === k)
  const save = useMutation({
    mutationFn: () => api.setWorkflow(rows),
    onSuccess: () => { setDraft(null); qc.invalidateQueries({ queryKey: ['workflow'] }); toast.success('Pipeline stages saved') },
    onError: (e: Error) => toast.error(e.message),
  })
  const edit = (i: number, patch: Partial<Stage>) => setDraft(rows.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const move = (i: number, d: -1 | 1) => { const r = [...rows]; [r[i], r[i + d]] = [r[i + d], r[i]]; setDraft(r) }
  return (
    <section>
      <h2 className="mb-2 font-medium">Pipeline stages</h2>
      <Card className="space-y-2 p-4">
        {rows.map((s, i) => (
          <div key={s.key} className="flex items-center gap-2">
            <Input className="w-56" aria-label="Stage name" value={s.label} onChange={(e) => edit(i, { label: e.target.value, ...(isSaved(s.key) ? {} : { key: slug(e.target.value) }) })} />
            <Select value={s.kind} onValueChange={(v) => v && edit(i, { kind: v as StageKind })}>
              <SelectTrigger className="w-44" aria-label="Stage type"><SelectValue>{KINDS.find((k) => k.v === s.kind)?.l}</SelectValue></SelectTrigger>
              <SelectContent>{KINDS.map((k) => <SelectItem key={k.v} value={k.v}>{k.l}</SelectItem>)}</SelectContent>
            </Select>
            <Button variant="ghost" size="sm" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</Button>
            <Button variant="ghost" size="sm" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</Button>
            <Button variant="ghost" size="sm" aria-label="Remove stage" onClick={() => setDraft(rows.filter((_, j) => j !== i))}><X /></Button>
          </div>
        ))}
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setDraft([...rows, { key: '', label: '', kind: 'active' }])}><Plus /> Add stage</Button>
          <Button disabled={!draft || save.isPending || rows.some((s) => !s.key || !s.label.trim())} onClick={() => save.mutate()}>Save stages</Button>
          {draft && <Button variant="ghost" onClick={() => setDraft(null)}>Discard</Button>}
        </div>
        <p className="text-xs text-muted-foreground">The first stage is where new candidates start. You need at least one Won and one Lost stage. Candidates can move between any stages.</p>
      </Card>
    </section>
  )
}
