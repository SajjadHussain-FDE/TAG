import { useState, type DragEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Upload } from 'lucide-react'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { buttonClass, Choice, Empty, PageHeader, Panel, Query, Status, TextLink, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  fileError, getCandidate, getJd, listCandidates, listOpenJobs, resumeFile, retryParsing, updateCandidate, uploadResumes, UPLOAD_TYPES,
  type Candidate, type CandidateSource, type Profile,
} from '@/services'

const SOURCES: CandidateSource[] = ['Naukri upload', 'Internal repository', 'Other']
const busy = (status?: string) => status === 'Uploaded' || status === 'Parsing'
const POLL_MS = 3000

export function Library() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'upload' ? 'upload' : 'resumes'
  const jd = params.get('jd') ?? ''
  const set = (k: string, v: string) => setParams((p) => { p.set(k, v); return p }, { replace: true })
  const jobs = useQuery({ queryKey: ['jds', 'open'], queryFn: listOpenJobs })
  // a Manager working on a teammate's job: it is not in their own list
  const elsewhere = !!jd && !!jobs.data && !jobs.data.some((j) => j.id === jd)
  const other = useQuery({ queryKey: ['jd', jd], queryFn: () => getJd(jd), enabled: elsewhere })
  const options = [...(jobs.data ?? []), ...(elsewhere && other.data && other.data.status !== 'Closed' ? [other.data] : [])].map((j) => ({ value: j.id, label: `${j.id} · ${j.title} · ${j.customer}` }))
  return (
    <>
      <PageHeader title="Resumes" sub="Upload resumes for a job. They are read and checked, ready for matching."
        actions={jd ? <Link to={`/matching/${jd}`} className={buttonClass()}>Next: see ranking</Link> : undefined} />
      <Tabs value={tab} onValueChange={(v) => set('tab', String(v))}>
        <TabsList>
          <TabsTrigger value="resumes">Uploaded</TabsTrigger>
          <TabsTrigger value="upload">Upload new</TabsTrigger>
        </TabsList>
        <TabsContent value="upload" className="pt-3"><UploadPanel jd={jd} jobs={options} onJob={(v) => set('jd', v)} /></TabsContent>
        <TabsContent value="resumes" className="pt-3"><Uploaded jd={jd} jobs={options} onJob={(v) => set('jd', v)} /></TabsContent>
      </Tabs>
    </>
  )
}

interface JobProps { jd: string; jobs: { value: string; label: string }[]; onJob: (v: string) => void }

function UploadPanel({ jd, jobs, onJob }: JobProps) {
  const qc = useQueryClient()
  const [source, setSource] = useState('')
  const upload = useMutation({
    mutationFn: (files: File[]) => uploadResumes(files, jd, source as CandidateSource),
    onSuccess: () => qc.invalidateQueries(),
    onError: (e) => toast.error(e.message),
  })
  const take = (list: FileList | null) => {
    if (!list?.length || upload.isPending) return
    if (!jd || !source) return void toast.error('Choose a job and a source first')
    const files = [...list]
    files.map(fileError).filter(Boolean).forEach((m) => toast.error(m))
    const good = files.filter((f) => !fileError(f))
    if (good.length) upload.mutate(good)
  }
  return (
    <div className="grid gap-4">
      <Panel title="Upload resumes">
        <div className="flex flex-wrap gap-3">
          <Choice label="Job *" value={jd} onChange={onJob} all="Choose a job" options={jobs} className="w-96" />
          <Choice label="Source *" value={source} onChange={setSource} all="Choose a source" options={SOURCES} className="w-64" />
        </div>
        <div className="grid justify-items-start gap-2 rounded-xl border border-dashed border-primary/40 bg-[#eef4fd] p-6"
          onDragOver={(e: DragEvent) => e.preventDefault()} onDrop={(e: DragEvent) => { e.preventDefault(); take(e.dataTransfer.files) }}>
          <span className="text-sm text-muted-foreground">Drop files or browse • PDF / DOCX / TXT up to 10 MB each, or a ZIP / Excel / CSV of candidates</span>
          <label className={`${buttonClass()} cursor-pointer has-focus-visible:ring-3`}>
            <Upload /> Choose files
            <input type="file" multiple className="sr-only" accept={UPLOAD_TYPES.map((t) => `.${t}`).join(',')} onChange={(e) => { take(e.target.files); e.target.value = '' }} />
          </label>
          {upload.isPending && <span role="status" className="text-sm">Uploading…</span>}
        </div>
      </Panel>
      {upload.data && (
        <Panel title={`${upload.data.items.length} uploaded`} actions={<TextLink to={`/resumes?jd=${jd}`}>See progress</TextLink>}>
          {upload.data.skipped.length > 0 && (
            <ul className="grid gap-1 text-sm">
              {upload.data.skipped.map((s, i) => <li key={i}><b>{s.name}</b>: <span className="text-muted-foreground">{s.reason}</span></li>)}
            </ul>
          )}
        </Panel>
      )}
    </div>
  )
}

function Uploaded({ jd, jobs, onJob }: JobProps) {
  const qc = useQueryClient()
  const [skip, setSkip] = useState(0)
  const [status, setStatus] = useState('')
  const query = useQuery({
    queryKey: ['candidates', jd, status, skip],
    queryFn: () => listCandidates({ jd, status, skip }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.pending ? POLL_MS : false),
  })
  const retry = useMutation({ mutationFn: retryParsing, onSuccess: () => qc.invalidateQueries(), onError: (e) => toast.error(e.message) })
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-end gap-3">
        <Choice label="Job" value={jd} onChange={(v) => { setSkip(0); onJob(v) }} all="All jobs" options={jobs} className="w-96" />
        <Choice label="Status" value={status} onChange={(v) => { setSkip(0); setStatus(v) }} all="Any status" options={['Uploaded', 'Parsing', 'Parsed', 'Failed']} />
        {!!query.data?.pending && <span role="status" className="pb-1.5 text-sm text-muted-foreground">Reading {query.data.pending} resume(s)…</span>}
      </div>
      <Query query={query} isEmpty={(d) => !d.total} empty={<Empty text="No resumes here yet."><Link to={`/resumes?tab=upload&jd=${jd}`} className={buttonClass()}>Upload resumes</Link></Empty>}>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Candidate</TableHead><TableHead>Job</TableHead><TableHead>Experience</TableHead><TableHead>Skills</TableHead>
                <TableHead>Status</TableHead><TableHead>Action</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.items.map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="font-medium">{c.name}<div className="text-xs font-normal text-muted-foreground">{c.id} · {c.fileName}</div></TableCell>
                  <TableCell>{c.jdTitle}<div className="text-xs text-muted-foreground">{c.jdId}</div></TableCell>
                  <TableCell>{c.experience ? `${c.experience} yrs` : '—'}</TableCell>
                  <TableCell className="max-w-64 truncate">{c.skills.join(', ') || '—'}</TableCell>
                  <TableCell><Status value={c.status} />{c.error && <div className="max-w-64 text-xs whitespace-normal text-destructive">{c.error}</div>}</TableCell>
                  <TableCell>
                    {c.status === 'Failed'
                      ? <Button variant="link" className="p-0" disabled={retry.isPending} onClick={() => retry.mutate(c.id)}>Retry</Button>
                      : <TextLink to={`/resumes/${c.id}`}>View</TextLink>}
                  </TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
            <Pager total={d.total} skip={d.skip} limit={d.limit} onSkip={setSkip} />
          </Card>
        )}
      </Query>
    </div>
  )
}

/** A plain link cannot send the sign-in token, so the file is fetched first. */
async function openOriginal(c: Candidate) {
  try {
    const url = URL.createObjectURL(await resumeFile(c.id))
    Object.assign(document.createElement('a'), { href: url, download: c.fileName }).click()
    URL.revokeObjectURL(url)
  } catch (e) {
    toast.error((e as Error).message)
  }
}

function ProfileView({ profile: p, skills }: { profile: Profile; skills: string[] }) {
  return (
    <>
      <Panel title="Skills">
        <div className="flex flex-wrap gap-1.5">
          {skills.map((s) => <span key={s} title={p.evidence[s]} className="rounded-md bg-[#eef4fd] px-2 py-0.5 text-sm">{s}</span>)}
          {!skills.length && <span className="text-sm text-muted-foreground">None found</span>}
        </div>
        <p className="text-xs text-muted-foreground">Hover a skill to see the line it came from.</p>
      </Panel>
      <Panel title="Work experience">
        {p.summary && <p className="text-sm">{p.summary}</p>}
        {p.experience.map((j, i) => (
          <div key={i} className="text-sm">
            <p className="font-medium">{[j.title, j.employer].filter(Boolean).join(', ')}</p>
            <p className="text-xs text-muted-foreground">{[j.start, j.end].filter(Boolean).join(' – ') || 'Dates not given'}</p>
            <ul className="list-disc pl-5">{j.achievements.map((a, n) => <li key={n}>{a}</li>)}</ul>
          </div>
        ))}
        {!p.experience.length && <p className="text-sm text-muted-foreground">None found</p>}
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Education and certifications">
          <ul className="grid gap-1 text-sm">
            {p.education.map((e, i) => <li key={i}>{[e.degree, e.institution, e.year].filter(Boolean).join(', ')}</li>)}
            {p.certifications.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </Panel>
        <Panel title="Projects">
          <ul className="grid gap-2 text-sm">{p.projects.map((x, i) => <li key={i}><b>{x.name}</b> {x.description}</li>)}</ul>
        </Panel>
      </div>
    </>
  )
}

export function CandidateDetail() {
  const { candidateId = '' } = useParams()
  const query = useQuery({
    queryKey: ['candidate', candidateId],
    queryFn: () => getCandidate(candidateId),
    refetchInterval: (q) => (busy(q.state.data?.candidate.status) ? POLL_MS : false),
  })
  const qc = useQueryClient()
  const again = useMutation({ mutationFn: () => retryParsing(candidateId), onSuccess: () => qc.invalidateQueries(), onError: (e) => toast.error(e.message) })
  return (
    <Query query={query}>
      {({ candidate: c, matches }) => (
        <>
          <PageHeader title={c.name} sub={`${c.id} · ${c.role || 'Role unknown'} · ${c.location || 'Location unknown'} · ${c.experience ? `${c.experience} yrs` : 'experience unknown'}${c.jdId ? ` · for ${c.jdId} ${c.jdTitle}` : ''} · uploaded ${when(c.uploadedAt)}`}
            actions={<>
              <Status value={c.status} />
              {c.jdId && <Button variant="outline" onClick={() => openOriginal(c)}>Open original</Button>}
              {c.jdId && !busy(c.status) && <Button variant="outline" disabled={again.isPending} onClick={() => again.mutate()}>Read again</Button>}
              <Link to={c.jdId && !c.jdDeleted ? `/resumes?jd=${c.jdId}` : '/resumes'} className={buttonClass({ variant: 'outline' })}>Back</Link>
            </>} />
          <div className="grid gap-4">
            {c.error && <Panel title="Could not read this resume"><p className="text-sm text-destructive">{c.error}</p></Panel>}
            {!!c.warnings?.length && (
              <Panel title="Check these">
                <ul className="list-disc pl-5 text-sm">{c.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
              </Panel>
            )}
            <div className="grid gap-4 lg:grid-cols-2">
              {/* re-created when parsing fills the fields in */}
              <ContactForm key={`${c.id}-${c.status}`} candidate={c} />
              <Panel title="Matches">
                {matches.length === 0
                  ? <><p className="text-sm text-muted-foreground">Not scored against a JD yet.</p><TextLink to={c.jdDeleted ? '/jds' : c.jdId ? `/matching/${c.jdId}` : '/matching'}>{c.jdDeleted ? 'Go to job descriptions' : 'Go to AI Matching'}</TextLink></>
                  : <ul className="grid gap-2 text-sm">{matches.map((m) => (
                    <li key={m.jdId} className="flex flex-wrap items-center gap-2">
                      <TextLink to={`/matching/${m.jdId}/${c.id}`}>{m.jdId} · {m.jd.title}</TextLink><span className="font-semibold">{m.score}%</span><Status value={m.mandatory} />
                    </li>
                  ))}</ul>}
              </Panel>
            </div>
            {c.profile && <ProfileView profile={c.profile} skills={c.skills} />}
          </div>
        </>
      )}
    </Query>
  )
}

function ContactForm({ candidate }: { candidate: Candidate }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ name: candidate.name, email: candidate.email, phone: candidate.phone })
  const save = useMutation({
    mutationFn: () => updateCandidate(candidate.id, f),
    onSuccess: () => { toast.success('Profile updated'); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  const badEmail = !!f.email && !/^\S+@\S+\.\S+$/.test(f.email)
  return (
    <Panel title="Extracted details">
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        {(['name', 'email', 'phone'] as const).map((k) => (
          <div key={k} className="grid gap-1.5">
            <Label htmlFor={k} className="capitalize">{k}</Label>
            <Input id={k} value={f[k]} aria-invalid={(k === 'email' && badEmail) || (k === 'name' && !f.name.trim())} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
          </div>
        ))}
        {badEmail && <p className="text-sm text-destructive">Enter a valid email address.</p>}
        <Button type="submit" className="justify-self-start" disabled={badEmail || !f.name.trim() || save.isPending}>Save corrections</Button>
      </form>
    </Panel>
  )
}
