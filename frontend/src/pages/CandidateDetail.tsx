import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Download, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { MessageList } from '@/components/MessageList'
import { StatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { Input } from '@/components/ui/input'
import { api, fmtWhen, type Interview, type Status } from '@/lib/api'
import { useStages } from '@/lib/stages'

export default function CandidateDetail() {
  const { id = '' } = useParams()
  const { stages } = useStages()
  const qc = useQueryClient()
  const { data: c, isLoading, error } = useQuery({ queryKey: ['candidate', id], queryFn: () => api.candidate(id) })
  const [reply, setReply] = useState('')
  const refresh = () => qc.invalidateQueries()
  const onError = (e: Error) => toast.error(e.message)

  const setStatus = useMutation({ mutationFn: (s: Status) => api.setStatus(id, s), onSuccess: refresh, onError })
  const setDoc = useMutation({ mutationFn: (v: { id: string; received: boolean }) => api.setDoc(v.id, v.received), onSuccess: refresh, onError })
  const setOb = useMutation({ mutationFn: (v: { id: string; done: boolean }) => api.setOnboarding(v.id, v.done), onSuccess: refresh, onError })
  const uploadResume = useMutation({ mutationFn: (f: File) => api.uploadResume(id, f), onSuccess: refresh, onError })
  const [note, setNote] = useState('')
  const analyze = useMutation({ mutationFn: () => api.analyzeCandidate(id), onSuccess: refresh, onError })
  const parse = useMutation({ mutationFn: () => api.parseResume(id), onSuccess: () => { toast.success('Resume parsed'); refresh() }, onError })
  const outreach = useMutation({
    mutationFn: () => api.draftOutreach(id, 'outreach', note),
    onSuccess: (a) => { setNote(''); toast.success(a.status === 'pending' ? 'Drafted: waiting for approval (see Approvals)' : 'Sent'); refresh() }, onError,
  })
  const simulate = useMutation({
    mutationFn: () => api.candidateReply(id, reply),
    onSuccess: (r) => { setReply(''); toast.success(r.reply || 'Agent handled the reply'); refresh() },
    onError,
  })

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (error || !c) return <p className="text-sm text-red-600">{(error as Error)?.message ?? 'Not found'}</p>

  return (
    <div className="mx-auto max-w-5xl">
      <Link to="/candidates" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Candidates</Link>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div>
          <h1 className="text-xl font-semibold">{c.name}</h1>
          <p className="text-sm text-muted-foreground">
            {c.role}{c.job?.client_name ? ` · ${c.job.client_name}` : ''}{c.hiring_manager ? ` · contact: ${c.hiring_manager.name}` : ''}
          </p>
          <p className="text-sm text-muted-foreground">
            {[c.email, c.phone, c.current_company, c.experience_years != null ? `${c.experience_years} yrs` : '', c.source ? `via ${c.source}` : ''].filter(Boolean).join(' · ')}
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <StatusBadge status={c.status} />
          <Select value={c.status} onValueChange={(v) => v && setStatus.mutate(v as Status)}>
            <SelectTrigger className="w-44" aria-label="Move to stage"><SelectValue>{stages.find((x) => x.key === c.status)?.label ?? c.status}</SelectValue></SelectTrigger>
            <SelectContent>{stages.map((x) => <SelectItem key={x.key} value={x.key}>{x.label}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">Resume:</span>
        {c.resume_file_id
          ? <Button variant="outline" size="sm" onClick={() => api.downloadResume(id).catch(onError)}><Download /> Download</Button>
          : <span className="text-muted-foreground">none yet</span>}
        <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-muted">
          <Upload className="size-3.5" /> {c.resume_file_id ? 'Replace' : 'Upload'}
          <input type="file" className="sr-only" accept=".pdf,.doc,.docx,.txt,.rtf" aria-label="Upload resume"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadResume.mutate(f); e.target.value = '' }} />
        </label>
      </div>

      <Card className="mb-4">
        <CardHeader><CardTitle>AI assistant</CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => analyze.mutate()} disabled={analyze.isPending || !c.job}>{analyze.isPending ? 'Analysing…' : 'Analyse fit'}</Button>
            <Button size="sm" variant="outline" onClick={() => parse.mutate()} disabled={parse.isPending || !c.resume_file_id}>Parse resume</Button>
            <Input className="min-w-48 flex-1" placeholder="Note for the outreach email (e.g. why this role)" value={note} onChange={(e) => setNote(e.target.value)} />
            <Button size="sm" onClick={() => outreach.mutate()} disabled={outreach.isPending}>Draft outreach</Button>
          </div>
          {c.analysis && (
            <div>
              <span className="font-medium">{c.analysis.score}/100 · {c.analysis.recommendation}</span> — {c.analysis.summary}
              <div className="text-muted-foreground">Strengths: {c.analysis.strengths.join(', ') || 'none'} · Gaps: {c.analysis.gaps.join(', ') || 'none'}</div>
            </div>
          )}
          {c.parsed_profile?.skills?.length ? <div className="text-muted-foreground">Skills: {c.parsed_profile.skills.join(', ')}</div> : null}
          {c.profile && Object.keys(c.profile).length > 0 && <div className="text-muted-foreground">From their replies: {Object.entries(c.profile).map(([k, v]) => `${k.replace('_', ' ')}: ${Array.isArray(v) ? v.join('; ') : String(v)}`).join(' · ')}</div>}
        </CardContent>
      </Card>

      <Tabs defaultValue="interviews">
        <TabsList>
          <TabsTrigger value="interviews">Interviews</TabsTrigger>
          <TabsTrigger value="feedback">Client feedback</TabsTrigger>
          <TabsTrigger value="tasks">Tasks</TabsTrigger>
          <TabsTrigger value="checklists">Checklists</TabsTrigger>
          <TabsTrigger value="messages">Messages</TabsTrigger>
          <TabsTrigger value="activity">History</TabsTrigger>
        </TabsList>

        <TabsContent value="checklists" className="mt-4 grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Documents</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              {c.documents.length === 0 && <p className="text-sm text-muted-foreground">None requested.</p>}
              {c.documents.map((d) => (
                <label key={d.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={d.received} onCheckedChange={(v) => setDoc.mutate({ id: d.id, received: !!v })} />
                  <span className={d.received ? 'text-muted-foreground line-through' : ''}>{d.name}</span>
                  {!d.received && d.last_requested_at && <Badge variant="outline" className="ml-auto">chased {new Date(d.last_requested_at).toLocaleDateString()}</Badge>}
                </label>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Onboarding</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              {c.onboarding.length === 0 && <p className="text-sm text-muted-foreground">No onboarding items. Ask TAG to add some.</p>}
              {c.onboarding.map((o) => (
                <label key={o.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={o.done} onCheckedChange={(v) => setOb.mutate({ id: o.id, done: !!v })} />
                  <span className={o.done ? 'text-muted-foreground line-through' : ''}>{o.title}</span>
                </label>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="interviews" className="mt-4 grid gap-4">
          <ScheduleInterview id={id} onDone={refresh} />
          <Card>
            <CardContent className="flex flex-col gap-3">
              {c.interviews.length === 0 && <p className="text-sm text-muted-foreground">No interviews yet.</p>}
              {c.interviews.map((i) => <InterviewRow key={i.id} i={i} onDone={refresh} />)}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="feedback" className="mt-4 grid gap-4">
          <FeedbackForm id={id} onDone={refresh} />
          <Card>
            <CardContent className="flex flex-col gap-2 text-sm">
              {c.activities.filter((a) => a.type === 'feedback').length === 0 && <p className="text-muted-foreground">No client feedback yet.</p>}
              {c.activities.filter((a) => a.type === 'feedback').map((a) => (
                <div key={a.id} className="flex gap-3">
                  <span className="w-40 shrink-0 text-xs text-muted-foreground">{new Date(a.created_at).toLocaleString()}</span>
                  <span>{a.text} {a.meta?.decision ? <Badge variant="secondary" className="ml-1 capitalize">{String(a.meta.decision)}</Badge> : null}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="tasks" className="mt-4"><CandidateTasks id={id} onDone={refresh} /></TabsContent>

        <TabsContent value="messages" className="mt-4 grid gap-4">
          <Card>
            <CardHeader><CardTitle>Simulate candidate reply</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              <Textarea value={reply} onChange={(e) => setReply(e.target.value)} placeholder={`e.g. "Hi, can we do Thursday at 3pm instead?"`} />
              <Button className="self-end" disabled={!reply.trim() || simulate.isPending} onClick={() => simulate.mutate()}>
                {simulate.isPending ? 'TAG is working…' : 'Send as candidate'}
              </Button>
            </CardContent>
          </Card>
          <MessageList messages={[...c.messages].reverse()} />
        </TabsContent>

        <TabsContent value="activity" className="mt-4">
          <Card>
            <CardContent className="flex flex-col gap-2 text-sm">
              {c.activities.length === 0 && <p className="text-muted-foreground">No activity yet.</p>}
              {c.activities.map((a) => (
                <div key={a.id} className="flex gap-3">
                  <span className="w-40 shrink-0 text-xs text-muted-foreground">{new Date(a.created_at).toLocaleString()}</span>
                  <span><Badge variant="outline" className="mr-2 capitalize">{a.type ?? 'note'}</Badge>{a.text}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}

function ScheduleInterview({ id, onDone }: { id: string; onDone: () => void }) {
  const [f, setF] = useState({ starts_at: '', round: '', mode: 'video', interviewer: '' })
  const add = useMutation({
    mutationFn: () => api.addInterview(id, f),
    onSuccess: () => { setF({ starts_at: '', round: '', mode: 'video', interviewer: '' }); onDone() },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Card>
      <CardHeader><CardTitle>Schedule an interview</CardTitle></CardHeader>
      <CardContent className="flex flex-wrap items-end gap-2">
        <Input className="w-52" type="datetime-local" aria-label="Interview time" value={f.starts_at} onChange={(e) => setF({ ...f, starts_at: e.target.value })} />
        <Input className="w-36" placeholder="Round (e.g. Technical)" aria-label="Round" value={f.round} onChange={(e) => setF({ ...f, round: e.target.value })} />
        <Select value={f.mode} onValueChange={(v) => v && setF({ ...f, mode: v })}>
          <SelectTrigger className="w-28 capitalize" aria-label="Mode"><SelectValue>{f.mode}</SelectValue></SelectTrigger>
          <SelectContent>{['video', 'phone', 'onsite'].map((m) => <SelectItem key={m} value={m} className="capitalize">{m}</SelectItem>)}</SelectContent>
        </Select>
        <Input className="w-44" placeholder="Interviewer (default: client contact)" aria-label="Interviewer" value={f.interviewer} onChange={(e) => setF({ ...f, interviewer: e.target.value })} />
        <Button disabled={!f.starts_at || add.isPending} onClick={() => add.mutate()}>Schedule</Button>
      </CardContent>
    </Card>
  )
}

function InterviewRow({ i, onDone }: { i: Interview; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [result, setResult] = useState<'pass' | 'fail' | 'hold'>('pass')
  const [feedback, setFeedback] = useState('')
  const save = useMutation({
    mutationFn: () => api.updateInterview(i.id, { status: 'completed', result, feedback }),
    onSuccess: () => { setOpen(false); onDone() }, onError: (e: Error) => toast.error(e.message),
  })
  const done = i.status === 'completed' || i.status === 'cancelled' || i.status === 'no_show'
  return (
    <div className="text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium">{fmtWhen(i.starts_at)}</span>
        <span className="text-muted-foreground">{[i.round, i.mode, `${i.duration_min} min`, i.interviewer ?? 'no interviewer'].filter(Boolean).join(' · ')}</span>
        <Badge variant="secondary" className="ml-auto capitalize">{i.status.replace('_', ' ')}</Badge>
        {i.result && <Badge className="capitalize">{i.result}</Badge>}
        {!done && <Button variant="ghost" size="sm" onClick={() => setOpen(!open)}>Record outcome</Button>}
      </div>
      {i.feedback && <p className="mt-1 text-muted-foreground">Feedback: {i.feedback}</p>}
      {open && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Select value={result} onValueChange={(v) => v && setResult(v as typeof result)}>
            <SelectTrigger className="w-28 capitalize" aria-label="Result"><SelectValue>{result}</SelectValue></SelectTrigger>
            <SelectContent>{['pass', 'fail', 'hold'].map((r) => <SelectItem key={r} value={r} className="capitalize">{r}</SelectItem>)}</SelectContent>
          </Select>
          <Input className="w-80" placeholder="Feedback" aria-label="Interview feedback" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>Save</Button>
        </div>
      )}
    </div>
  )
}

function FeedbackForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [text, setText] = useState('')
  const [decision, setDecision] = useState<'approved' | 'rejected' | 'hold' | 'none'>('none')
  const add = useMutation({
    mutationFn: () => api.addFeedback(id, text, decision === 'none' ? null : decision),
    onSuccess: () => { setText(''); setDecision('none'); onDone() }, onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Card>
      <CardHeader><CardTitle>Log client feedback</CardTitle></CardHeader>
      <CardContent className="flex flex-col gap-2">
        <Textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="What did the client say about this candidate?" />
        <div className="flex items-center gap-2">
          <Select value={decision} onValueChange={(v) => v && setDecision(v as typeof decision)}>
            <SelectTrigger className="w-40 capitalize" aria-label="Client decision"><SelectValue>{decision === 'none' ? 'No decision' : decision}</SelectValue></SelectTrigger>
            <SelectContent>{['none', 'approved', 'rejected', 'hold'].map((d) => <SelectItem key={d} value={d} className="capitalize">{d === 'none' ? 'No decision' : d}</SelectItem>)}</SelectContent>
          </Select>
          <Button className="ml-auto" disabled={!text.trim() || add.isPending} onClick={() => add.mutate()}>Add feedback</Button>
        </div>
      </CardContent>
    </Card>
  )
}

function CandidateTasks({ id, onDone }: { id: string; onDone: () => void }) {
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const tasks = useQuery({ queryKey: ['tasks', 'candidate'], queryFn: () => api.tasks({ status: 'all', limit: 200 }) }).data?.items.filter((t) => t.candidate_id === id) ?? []
  const onError = (e: Error) => toast.error(e.message)
  const add = useMutation({ mutationFn: () => api.createTask({ title, due_at: due, candidate_id: id }), onSuccess: () => { setTitle(''); setDue(''); onDone() }, onError })
  const toggle = useMutation({ mutationFn: (t: { id: string; status: 'open' | 'done' }) => api.setTask(t.id, t.status), onSuccess: onDone, onError })
  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (title.trim() && due) add.mutate() }}>
          <Input className="w-72" placeholder="Follow-up (e.g. Chase documents)" aria-label="Task title" value={title} onChange={(e) => setTitle(e.target.value)} />
          <Input className="w-52" type="datetime-local" aria-label="Due" value={due} onChange={(e) => setDue(e.target.value)} />
          <Button type="submit" variant="outline" disabled={!title.trim() || !due}>Add task</Button>
        </form>
        {tasks.length === 0 && <p className="text-sm text-muted-foreground">No follow-ups for this candidate.</p>}
        {tasks.map((t) => (
          <label key={t.id} className="flex items-center gap-2 text-sm">
            <Checkbox checked={t.status === 'done'} onCheckedChange={(v) => toggle.mutate({ id: t.id, status: v ? 'done' : 'open' })} />
            <span className={t.status === 'done' ? 'text-muted-foreground line-through' : ''}>{t.title}</span>
            <span className="ml-auto text-xs text-muted-foreground">{fmtWhen(t.due_at)} · {t.assignee_name}</span>
          </label>
        ))}
      </CardContent>
    </Card>
  )
}
