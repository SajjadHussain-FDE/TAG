import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, Check, Download, Upload } from 'lucide-react'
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
import { api, fmtWhen, type Interview, type Stage, type Status } from '@/lib/api'
import { useStages } from '@/lib/stages'

export default function CandidateDetail() {
  const { id = '' } = useParams()
  const { of, flows } = useStages()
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
      <Link to="/" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Dashboard</Link>
      <Card className="mb-4 gap-5 rounded-2xl p-6 shadow-sm">
        <div className="flex flex-wrap items-start gap-4">
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-primary/10 text-lg font-semibold text-primary">{c.name.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('')}</span>
          <div className="min-w-0 flex-1">
            <h1 className="text-2xl font-semibold">{c.name}</h1>
            <p className="text-muted-foreground">{c.role}{c.job?.client_name ? ` at ${c.job.client_name}` : ''}</p>
            <p className="text-sm text-muted-foreground">{[c.email, c.phone].filter(Boolean).join(' · ')}</p>
          </div>
          <div className="flex items-center gap-2 text-sm">
            <StatusBadge status={c.status} />
            {c.resume_file_id
              ? <Button variant="outline" size="sm" onClick={() => api.downloadResume(id).catch(onError)}><Download /> Resume</Button>
              : <span className="text-muted-foreground">No resume</span>}
            <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-muted">
              <Upload className="size-3.5" /> {c.resume_file_id ? 'Replace' : 'Upload'}
              <input type="file" className="sr-only" accept=".pdf,.doc,.docx,.txt,.rtf" aria-label="Upload resume"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadResume.mutate(f); e.target.value = '' }} />
            </label>
          </div>
        </div>

        <div>
          <h2 className="mb-1 text-sm font-medium">Summary</h2>
          <p className="text-sm text-muted-foreground">
            {c.parsed_profile?.summary || c.analysis?.summary || 'No summary yet. Upload a resume, then use “Parse resume” under AI assistant to generate one.'}
          </p>
        </div>

        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          {[
            ['Role', c.role], ['Client', c.job?.client_name], ['Current company', c.current_company],
            ['Experience', c.experience_years != null ? `${c.experience_years} years` : ''], ['Source', c.source], ['Client contact', c.hiring_manager?.name],
          ].map(([k, v]) => (
            <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-medium">{v || '—'}</dd></div>
          ))}
        </dl>

        <div>
          <h2 className="mb-2 text-sm font-medium">Progress in {flows.find((f) => f.id === (c.job?.flow_id ?? 'default'))?.name ?? 'the hiring flow'}</h2>
          <FlowProgress stages={of(c.job?.flow_id)} current={c.status} onMove={(key) => setStatus.mutate(key)} busy={setStatus.isPending} />
        </div>
      </Card>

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

/** The job's flow as a row of steps: done steps ticked, the current one filled, the rest open. Click a step to move the candidate there. */
function FlowProgress({ stages, current, onMove, busy }: { stages: Stage[]; current: string; onMove: (key: string) => void; busy: boolean }) {
  const path = stages.filter((s) => s.kind !== 'lost')
  const lost = stages.filter((s) => s.kind === 'lost')
  const at = path.findIndex((s) => s.key === current)
  return (
    <div className="flex flex-wrap items-center gap-y-2">
      <ol className="flex flex-wrap items-center gap-y-2">
        {path.map((s, i) => {
          const state = at === -1 ? 'todo' : i < at ? 'done' : i === at ? 'now' : 'todo'
          return (
            <li key={s.key} className="flex items-center">
              {i > 0 && <span className={`mx-1 h-0.5 w-4 sm:w-6 ${state === 'todo' ? 'bg-muted' : 'bg-primary'}`} />}
              <button disabled={busy} onClick={() => state !== 'now' && onMove(s.key)} aria-current={state === 'now' ? 'step' : undefined} title={state === 'now' ? 'Current step' : `Move to ${s.label}`}
                className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs ${state === 'now' ? 'border-primary bg-primary font-medium text-primary-foreground' : state === 'done' ? 'border-primary/30 bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-muted'}`}>
                {state === 'done' && <Check className="size-3" />}{s.label}
              </button>
            </li>
          )
        })}
      </ol>
      {lost.map((s) => (
        <button key={s.key} disabled={busy} onClick={() => current !== s.key && onMove(s.key)} aria-current={current === s.key ? 'step' : undefined}
          className={`ml-4 rounded-full border px-3 py-1 text-xs ${current === s.key ? 'border-red-600 bg-red-600 font-medium text-white' : 'border-red-200 text-red-700 hover:bg-red-50'}`}>{s.label}</button>
      ))}
    </div>
  )
}
