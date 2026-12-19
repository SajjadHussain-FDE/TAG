import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Plus, X } from 'lucide-react'
import { AddCandidateDialog } from '@/components/AddCandidateDialog'
import { Pager } from '@/components/Pager'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, fmtWhen, PAGE_SIZE, STATUSES } from '@/lib/api'

const ALL = 'all'

export default function Candidates() {
  const nav = useNavigate()
  const [adding, setAdding] = useState(false)
  const [params, setParams] = useSearchParams()
  // Filters, search and page live in the URL so they survive opening a candidate and pressing Back. The server does the filtering/paging.
  const status = params.get('status') ?? ALL
  const role = params.get('role') ?? ALL
  const q = params.get('q') ?? ''
  const skip = Number(params.get('skip') ?? 0) || 0
  const setParam = (key: string, value: string | null) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p)
        if (!value || value === ALL) next.delete(key)
        else next.set(key, value)
        if (key !== 'skip') next.delete('skip') // a new filter starts from page 1
        return next
      },
      { replace: true },
    )

  const { data, isLoading, error } = useQuery({
    queryKey: ['candidates', { status, role, q, skip }],
    queryFn: () => api.candidates({ status: status === ALL ? undefined : status, role: role === ALL ? undefined : role, q, limit: PAGE_SIZE, skip }),
    placeholderData: keepPreviousData,
  })
  // Role options cover the whole company (not just this page), and refresh when a candidate is added.
  const roles = useQuery({ queryKey: ['candidates', 'roles'], queryFn: api.candidateRoles }).data ?? []
  const rows = data?.items
  const filtered = status !== ALL || role !== ALL || q !== ''

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Candidates</h1>
        <Button variant="outline" onClick={() => setAdding(true)}><Plus /> Add candidate</Button>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Select value={status} onValueChange={(v) => setParam('status', v)}>
          <SelectTrigger className="w-44 capitalize" aria-label="Filter by status">
            <SelectValue>{status === ALL ? 'All statuses' : status}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All statuses</SelectItem>
            {STATUSES.map((s) => <SelectItem key={s} value={s} className="capitalize">{s}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={role} onValueChange={(v) => setParam('role', v)}>
          <SelectTrigger className="w-52" aria-label="Filter by role">
            <SelectValue>{role === ALL ? 'All roles' : role}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All roles</SelectItem>
            {roles.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
          </SelectContent>
        </Select>
        <Input className="w-56" placeholder="Search name…" aria-label="Search candidates" value={q} onChange={(e) => setParam('q', e.target.value)} />
        {filtered && (
          <Button variant="ghost" size="sm" onClick={() => setParams({}, { replace: true })}><X /> Clear</Button>
        )}
        {data && <span className="ml-auto text-sm text-muted-foreground">{data.total} candidate{data.total === 1 ? '' : 's'}</span>}
      </div>

      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead><TableHead>Role</TableHead><TableHead>Status</TableHead>
              <TableHead>Hiring manager</TableHead><TableHead>Documents</TableHead><TableHead>Next interview</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={6} className="text-muted-foreground">Loading…</TableCell></TableRow>}
            {error && <TableRow><TableCell colSpan={6} className="text-red-600">{(error as Error).message}</TableCell></TableRow>}
            {rows?.length === 0 && (
              <TableRow><TableCell colSpan={6} className="text-muted-foreground">No candidates match these filters.</TableCell></TableRow>
            )}
            {rows?.map((c) => (
              <TableRow key={c.id} className="cursor-pointer" onClick={() => nav(`/candidates/${c.id}`)}>
                <TableCell className="font-medium">{c.name}<div className="text-xs font-normal text-muted-foreground">{c.email}</div></TableCell>
                <TableCell>{c.role}</TableCell>
                <TableCell><StatusBadge status={c.status} /></TableCell>
                <TableCell>{c.hiring_manager ?? '—'}</TableCell>
                <TableCell>{c.docs_total ? `${c.docs_received}/${c.docs_total}` : '—'}</TableCell>
                <TableCell>{c.next_interview ? fmtWhen(c.next_interview) : '—'}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && <Pager total={data.total} skip={skip} limit={PAGE_SIZE} onSkip={(s) => setParam('skip', s ? String(s) : null)} />}
      </Card>
      <AddCandidateDialog open={adding} onOpenChange={setAdding} />
    </div>
  )
}
