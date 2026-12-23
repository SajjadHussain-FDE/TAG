import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { PageHeader } from '@/components/PageHeader'
import { slug, StageEditor } from '@/components/StageEditor'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api, type Flow, type Stage } from '@/lib/api'

/** A flow from step names: the given steps in progress, then Joined and Rejected. */
const steps = (...labels: string[]): Stage[] => [
  ...labels.map((l) => ({ key: slug(l), label: l, kind: 'active' as const })),
  { key: 'joined', label: 'Joined', kind: 'won' }, { key: 'rejected', label: 'Rejected', kind: 'lost' },
]
const TEMPLATES: Record<string, { label: string; stages: Stage[] | null }> = {
  copy: { label: 'Copy of an existing flow', stages: null },
  fast: { label: 'Fast-track (3 steps)', stages: steps('Sourced', 'Interview', 'Offer') },
  tech: { label: 'Technical hiring (rounds)', stages: steps('Sourced', 'Screening', 'Technical round 1', 'Technical round 2', 'Client interview', 'Offer', 'Joining') },
}

export default function Flows() {
  const qc = useQueryClient()
  const flows = useQuery({ queryKey: ['flows'], queryFn: api.flows }).data ?? []
  const [pick, setPick] = useState('default')
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [tpl, setTpl] = useState('fast')
  const [from, setFrom] = useState('default')
  const flow = flows.find((f) => f.id === pick) ?? flows[0]
  const refresh = () => qc.invalidateQueries({ queryKey: ['flows'] })
  const onError = (e: Error) => toast.error(e.message)

  const create = useMutation({
    mutationFn: (v: { name: string; stages: Stage[] }) => api.createFlow(v.name, v.stages),
    onSuccess: (r) => { setCreating(false); setName(''); setPick(r.id); refresh(); toast.success('Flow created. Now assign it to a client or a job.') }, onError,
  })
  const save = useMutation({
    mutationFn: (v: { flow: Flow; name: string; stages: Stage[] }) => (v.flow.id === 'default' ? api.setWorkflow(v.stages) : api.saveFlow(v.flow.id, v.name, v.stages)),
    onSuccess: () => { refresh(); toast.success('Flow saved') }, onError,
  })
  const del = useMutation({ mutationFn: (id: string) => api.deleteFlow(id), onSuccess: () => { setPick('default'); refresh(); toast.success('Flow deleted') }, onError })
  const duplicate = (f: Flow) => create.mutate({ name: `${f.name} (copy)`, stages: f.stages })
  const startStages = TEMPLATES[tpl].stages ?? flows.find((f) => f.id === from)?.stages ?? []

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Hiring flows" description="A flow is the ordered steps a hiring process follows, for example Sourced, Interview, Offer, Joined. Design it once, then reuse it: give a client a default flow, or pick a different one for a single role.">
        <Button onClick={() => setCreating(true)}><Plus /> New flow</Button>
      </PageHeader>

      {creating && (
        <Card className="mb-4 space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input className="max-w-64" autoFocus placeholder="Flow name, e.g. Enterprise clients" aria-label="Flow name" value={name} onChange={(e) => setName(e.target.value)} />
            <Select value={tpl} onValueChange={(v) => v && setTpl(v)}>
              <SelectTrigger className="w-60" aria-label="Start from"><SelectValue>{TEMPLATES[tpl].label}</SelectValue></SelectTrigger>
              <SelectContent>{Object.entries(TEMPLATES).map(([k, t]) => <SelectItem key={k} value={k}>{t.label}</SelectItem>)}</SelectContent>
            </Select>
            {tpl === 'copy' && (
              <Select value={from} onValueChange={(v) => v && setFrom(v)}>
                <SelectTrigger className="w-52" aria-label="Flow to copy"><SelectValue>{flows.find((f) => f.id === from)?.name}</SelectValue></SelectTrigger>
                <SelectContent>{flows.map((f) => <SelectItem key={f.id} value={f.id}>{f.name}</SelectItem>)}</SelectContent>
              </Select>
            )}
          </div>
          <p className="text-sm text-muted-foreground">Starts with: {startStages.map((s) => s.label).join(' → ')}. You can edit every step next.</p>
          <div className="flex gap-2">
            <Button disabled={!name.trim() || create.isPending} onClick={() => create.mutate({ name: name.trim(), stages: startStages })}>Create flow</Button>
            <Button variant="ghost" onClick={() => setCreating(false)}>Cancel</Button>
          </div>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-[16rem_1fr]">
        <nav aria-label="Flows" className="grid content-start gap-1">
          {flows.map((f) => (
            <button key={f.id} onClick={() => setPick(f.id)} aria-current={f.id === flow?.id ? 'true' : undefined}
              className={`rounded-md border px-3 py-2 text-left text-sm ${f.id === flow?.id ? 'border-foreground/30 bg-background font-medium shadow-xs' : 'border-transparent text-muted-foreground hover:bg-muted/60'}`}>
              <div>{f.name}</div>
              <div className="text-xs font-normal text-muted-foreground">{f.stages.length} steps · {f.clients} client{f.clients === 1 ? '' : 's'} · {f.jobs} job{f.jobs === 1 ? '' : 's'}</div>
            </button>
          ))}
        </nav>

        {flow && (
          <FlowPanel key={flow.id} flow={flow} saving={save.isPending}
            onSave={(n, stages) => save.mutate({ flow, name: n, stages })} onDuplicate={() => duplicate(flow)} onDelete={() => del.mutate(flow.id)} />
        )}
      </div>
    </div>
  )
}

function FlowPanel({ flow, saving, onSave, onDuplicate, onDelete }: { flow: Flow; saving: boolean; onSave: (name: string, stages: Stage[]) => void; onDuplicate: () => void; onDelete: () => void }) {
  const [name, setName] = useState(flow.name)
  const isDefault = flow.id === 'default'
  const used = flow.clients + flow.jobs
  return (
    <Card className="space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        {isDefault ? <h2 className="text-lg font-medium">{flow.name}</h2> : <Input className="max-w-72 text-base font-medium" aria-label="Flow name" value={name} onChange={(e) => setName(e.target.value)} />}
        {!isDefault && name.trim() && name !== flow.name && <Button size="sm" onClick={() => onSave(name.trim(), flow.stages)}>Save name</Button>}
        <div className="ml-auto flex gap-2">
          <Button variant="outline" size="sm" onClick={onDuplicate}><Copy /> Duplicate</Button>
          {!isDefault && <Button variant="outline" size="sm" disabled={used > 0} title={used ? 'Still used by a client or a job' : undefined} onClick={() => confirm(`Delete “${flow.name}”?`) && onDelete()}><Trash2 /> Delete</Button>}
        </div>
      </div>
      <p className="text-sm text-muted-foreground">
        {isDefault ? 'Used by every client and job that has no flow of its own. Only admins can change it.' : `Used by ${flow.clients} client${flow.clients === 1 ? '' : 's'} and ${flow.jobs} job${flow.jobs === 1 ? '' : 's'}. Assign it on the Clients page (default for a client) or on a job (for one role).`}
      </p>
      <StageEditor saved={flow.stages} saving={saving} onSave={(rows) => onSave(name.trim() || flow.name, rows)} />
    </Card>
  )
}
