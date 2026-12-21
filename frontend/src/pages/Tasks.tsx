import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api, fmtWhen, PAGE_SIZE } from '@/lib/api'

const VIEWS = { open: 'Open', overdue: 'Overdue', mine: 'Assigned to me', done: 'Done' } as const
type View = keyof typeof VIEWS

export default function Tasks() {
  const qc = useQueryClient()
  const [sp] = useSearchParams()
  const [view, setView] = useState<View>(sp.get('overdue') ? 'overdue' : 'open')
  const [skip, setSkip] = useState(0)
  const q = { limit: PAGE_SIZE, skip, status: view === 'done' ? 'done' : 'open', mine: view === 'mine', overdue: view === 'overdue' } as const
  const { data } = useQuery({ queryKey: ['tasks', 'list', view, skip], queryFn: () => api.tasks(q), placeholderData: keepPreviousData })
  const toggle = useMutation({
    mutationFn: (t: { id: string; status: 'open' | 'done' }) => api.setTask(t.id, t.status),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['tasks'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-semibold">Tasks</h1>
        <Select value={view} onValueChange={(v) => { if (v) { setView(v as View); setSkip(0) } }}>
          <SelectTrigger className="w-44" aria-label="Task view"><SelectValue>{VIEWS[view]}</SelectValue></SelectTrigger>
          <SelectContent>{(Object.keys(VIEWS) as View[]).map((k) => <SelectItem key={k} value={k}>{VIEWS[k]}</SelectItem>)}</SelectContent>
        </Select>
      </div>
      <p className="text-sm text-muted-foreground">Follow-ups are added from a candidate's page.</p>
      <Card className="divide-y p-0">
        {data?.items.length === 0 && <p className="p-4 text-sm text-muted-foreground">Nothing here.</p>}
        {data?.items.map((t) => (
          <label key={t.id} className="flex items-center gap-3 p-3 text-sm">
            <Checkbox checked={t.status === 'done'} onCheckedChange={(v) => toggle.mutate({ id: t.id, status: v ? 'done' : 'open' })} />
            <span className={t.status === 'done' ? 'text-muted-foreground line-through' : ''}>{t.title}</span>
            {t.candidate_id && t.candidate_name && <Link className="text-muted-foreground underline-offset-2 hover:underline" to={`/candidates/${t.candidate_id}`}>{t.candidate_name}</Link>}
            <span className={`ml-auto text-xs ${t.status === 'open' && t.due_at < new Date().toISOString().slice(0, 16) ? 'font-medium text-red-600' : 'text-muted-foreground'}`}>{fmtWhen(t.due_at)} · {t.assignee_name}</span>
          </label>
        ))}
        {data && <Pager total={data.total} skip={skip} limit={PAGE_SIZE} onSkip={setSkip} />}
      </Card>
    </div>
  )
}
