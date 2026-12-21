import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Plus, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { api, fmtWhen, type Job } from '@/lib/api'
import { useCan } from '@/lib/auth'
import { useStages } from '@/lib/stages'

const STATUS: Job['status'][] = ['open', 'on_hold', 'closed']

export default function Jobs() {
  const qc = useQueryClient()
  const manage = useCan()('jobs.manage')
  const [open, setOpen] = useState<string | null>(null)
  const [form, setForm] = useState({ title: '', client_id: '', client_contact_id: '', jd_text: '' })
  const [jd, setJd] = useState<File | null>(null)
  const clients = useQuery({ queryKey: ['clients'], queryFn: api.clients, enabled: manage }).data ?? []
  const client = clients.find((c) => c.id === form.client_id)
  const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api.jobs({ limit: 100 }) }).data
  const onError = (e: Error) => toast.error(e.message)
  const create = useMutation({
    mutationFn: async () => {
      const j = await api.createJob({ title: form.title, jd_text: form.jd_text, client_id: form.client_id || null, client_contact_id: form.client_contact_id || null })
      if (jd) await api.uploadJd(j.id, jd).catch((e: Error) => toast.error(`Job created, but the JD file failed: ${e.message}`))
      return j
    },
    onError,
    onSuccess: (j) => { setForm({ title: '', client_id: '', client_contact_id: '', jd_text: '' }); setJd(null); setOpen(j.id); qc.invalidateQueries({ queryKey: ['jobs'] }) },
  })

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <h1 className="text-xl font-semibold">Jobs</h1>
      {manage && (
        <Card className="space-y-2 p-4">
          <div className="flex gap-2">
            <Input placeholder="Job title" aria-label="Job title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            <Select value={form.client_id} onValueChange={(v) => setForm({ ...form, client_id: v ?? '', client_contact_id: '' })}>
              <SelectTrigger className="w-52" aria-label="Client"><SelectValue placeholder="Client…">{client?.name}</SelectValue></SelectTrigger>
              <SelectContent>{clients.map((c) => <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>)}</SelectContent>
            </Select>
            <Select value={form.client_contact_id} onValueChange={(v) => setForm({ ...form, client_contact_id: v ?? '' })}>
              <SelectTrigger className="w-52" aria-label="Client contact"><SelectValue placeholder="Client contact…">{client?.contacts.find((h) => h.id === form.client_contact_id)?.name}</SelectValue></SelectTrigger>
              <SelectContent>{(client?.contacts ?? []).map((h) => <SelectItem key={h.id} value={h.id}>{h.name}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {clients.length === 0 && <p className="text-xs text-muted-foreground">Add a client first on the Clients page.</p>}
          <Textarea placeholder="Job description" aria-label="Job description" value={form.jd_text} onChange={(e) => setForm({ ...form, jd_text: e.target.value })} />
          <div className="flex items-center gap-3">
            <label className="text-sm text-muted-foreground" htmlFor="jd-file">JD file (optional)</label>
            <Input id="jd-file" className="w-72" type="file" accept=".pdf,.doc,.docx,.txt,.rtf" onChange={(e) => setJd(e.target.files?.[0] ?? null)} />
            <Button variant="outline" disabled={!form.title.trim() || create.isPending} onClick={() => create.mutate()}><Plus /> Add job</Button>
          </div>
        </Card>
      )}
      {jobs?.items.length === 0 && <p className="text-sm text-muted-foreground">No jobs {manage ? 'yet.' : 'have been shared with you.'}</p>}
      {jobs?.items.map((j) => (
        <Card key={j.id} className="p-4">
          <button className="flex w-full items-center justify-between text-left" onClick={() => setOpen(open === j.id ? null : j.id)}>
            <span><span className="font-medium">{j.title}</span> <span className="text-sm text-muted-foreground">{j.client_name}</span></span>
            <span className="ml-auto mr-3"><Progress by={j.by_stage} /></span>
            <Badge variant="secondary" className="capitalize">{j.status.replace('_', ' ')}</Badge>
          </button>
          {open === j.id && <JobPanel id={j.id} manage={manage} />}
        </Card>
      ))}
    </div>
  )
}

/** Candidates per stage for a job, as small coloured chips. */
function Progress({ by }: { by?: Record<string, number> }) {
  const { stages } = useStages()
  const shown = stages.filter((s) => by?.[s.key])
  if (!shown.length) return <span className="text-xs text-muted-foreground">no candidates</span>
  return <span className="flex gap-1">{shown.map((s) => <Badge key={s.key} variant="outline" title={s.label}>{s.label}: {by![s.key]}</Badge>)}</span>
}

function JobPanel({ id, manage }: { id: string; manage: boolean }) {
  const qc = useQueryClient()
  const [text, setText] = useState('')
  const job = useQuery({ queryKey: ['jobs', id], queryFn: () => api.job(id) }).data
  const people = useQuery({ queryKey: ['org', 'people'], queryFn: api.people }).data ?? []
  const tree = useQuery({ queryKey: ['org', 'tree'], queryFn: api.orgTree }).data
  const refresh = () => qc.invalidateQueries({ queryKey: ['jobs'] })
  const onError = (e: Error) => toast.error(e.message)
  const patch = useMutation({ mutationFn: (status: Job['status']) => api.patchJob(id, { status }), onSuccess: refresh, onError })
  const dist = useMutation({ mutationFn: (b: { member_ids?: string[]; team_ids?: string[] }) => api.distributeJob(id, b), onSuccess: refresh, onError })
  const uploadJd = useMutation({ mutationFn: (f: File) => api.uploadJd(id, f), onSuccess: refresh, onError })
  const post = useMutation({ mutationFn: () => api.postJobUpdate(id, text), onSuccess: () => { setText(''); refresh() }, onError })
  if (!job) return <p className="mt-3 text-sm text-muted-foreground">Loading…</p>
  const label = (d: { member_id: string | null; team_id: string | null }) =>
    d.member_id ? people.find((p) => p.id === d.member_id)?.name ?? 'Member' : tree?.teams.find((t) => t.id === d.team_id)?.name ?? 'Team'

  return (
    <div className="mt-3 space-y-3 border-t pt-3 text-sm">
      <p className="whitespace-pre-wrap">{job.jd_text || <span className="text-muted-foreground">No description.</span>}</p>
      <div className="flex items-center gap-2">
        <span className="font-medium">JD file:</span>
        {job.jd_file_id ? <Button variant="outline" size="sm" onClick={() => api.downloadJd(id).catch(onError)}><Download /> Download</Button> : <span className="text-muted-foreground">none</span>}
        {manage && (
          <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-muted">
            <Upload className="size-3.5" /> {job.jd_file_id ? 'Replace' : 'Upload'}
            <input type="file" className="sr-only" accept=".pdf,.doc,.docx,.txt,.rtf" aria-label="Upload JD file"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadJd.mutate(f); e.target.value = '' }} />
          </label>
        )}
      </div>
      {manage && (
        <div className="flex flex-wrap items-center gap-2">
          <Select value={job.status} onValueChange={(v) => v && patch.mutate(v as Job['status'])}>
            <SelectTrigger className="w-36 capitalize" aria-label="Job status"><SelectValue>{job.status.replace('_', ' ')}</SelectValue></SelectTrigger>
            <SelectContent>{STATUS.map((s) => <SelectItem key={s} value={s} className="capitalize">{s.replace('_', ' ')}</SelectItem>)}</SelectContent>
          </Select>
          <Select value="" onValueChange={(v) => v && dist.mutate({ member_ids: [v] })}>
            <SelectTrigger className="w-44" aria-label="Share with person"><SelectValue>Share with person…</SelectValue></SelectTrigger>
            <SelectContent>{people.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent>
          </Select>
          <Select value="" onValueChange={(v) => v && dist.mutate({ team_ids: [v] })}>
            <SelectTrigger className="w-44" aria-label="Share with team"><SelectValue>Share with team…</SelectValue></SelectTrigger>
            <SelectContent>{(tree?.teams ?? []).filter((t) => t.status === 'active').map((t) => <SelectItem key={t.id} value={t.id}>{t.name}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      )}
      <div>Shared with: {job.distributions.length ? job.distributions.map((d) => <Badge key={d.id} variant="secondary" className="mr-1">{label(d)}</Badge>) : <span className="text-muted-foreground">nobody yet</span>}</div>
      <div>
        <div className="mb-1 font-medium">Client updates</div>
        {manage && (
          <form className="mb-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) post.mutate() }}>
            <Input placeholder="Post an update…" aria-label="Client update" value={text} onChange={(e) => setText(e.target.value)} />
            <Button type="submit" variant="outline">Post</Button>
          </form>
        )}
        {job.updates.length === 0 && <p className="text-muted-foreground">No updates.</p>}
        {job.updates.map((u) => <p key={u.id}><span className="text-muted-foreground">{fmtWhen(u.at)} · </span>{u.text}</p>)}
      </div>
    </div>
  )
}
