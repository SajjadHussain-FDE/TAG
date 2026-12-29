import { useState } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { buttonClass, Bar, Choice, downloadCsv, Empty, JdPeople, Mock, PageHeader, Panel, Query, Status, TextLink, useRole, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  assignFollowUp, createResume, getMatch, listIssues, listMatches, listScoredJds, resolveIssue, runMatching, selectCandidates,
  type Category, type Evidence, type Issue, type RankedMatch, type Resolution,
} from '@/services'

const CATEGORIES: [Category, string, string][] = [
  ['technical', 'Technical skills', '#2266be'], ['experience', 'Experience', '#2aa7bc'], ['responsibilities', 'Responsibilities', '#7054bf'],
  ['domain', 'Domain', '#1a9662'], ['education', 'Education', '#2266be'], ['certifications', 'Certifications', '#e09522'],
]
const fitOf = (score: number) => (score >= 70 ? 'Good fit' : score >= 50 ? 'Partial fit' : 'Not relevant')
const FITS: Record<string, string> = { good: 'Good fit', partial: 'Partial fit', none: 'Not relevant' }
const MockScore = () => <Mock>Mock score</Mock>

export function Ranked() {
  const { jdId } = useParams()
  return jdId ? <JobRanking key={jdId} jdId={jdId} /> : <NewestJob />
}

/** /matching opens the most recently updated real job that is Active. */
function NewestJob() {
  const jds = useQuery({ queryKey: ['scored-jds', ''], queryFn: () => listScoredJds('') })
  return (
    <Query query={jds}>
      {(all) => {
        const real = all.filter((j) => !j.sample && j.status === 'Active').sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
        return <Navigate to={`/matching/${real[0]?.id ?? 'JD-1042'}`} replace />
      }}
    </Query>
  )
}

function JobRanking({ jdId }: { jdId: string }) {
  const [params, setParams] = useSearchParams()
  const qc = useQueryClient()
  const { canExport } = useRole()
  const [local, setLocal] = useState<string[]>([]) // sample jobs have no server record to hold a selection
  const [comparing, setComparing] = useState(false)
  const get = (k: string) => params.get(k) ?? ''
  const set = (key: string, value: string) => setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  const key = ['matches', jdId]
  const query = useQuery({ queryKey: key, queryFn: () => listMatches(jdId), refetchInterval: (s) => (s.state.data?.pending ? 3000 : false) })
  const data = query.data
  const sample = !!data?.jd.sample
  const all = data?.items ?? []
  const isPicked = (m: RankedMatch) => (sample ? local.includes(m.candidateId) : !!m.selected)
  const chosen = all.filter(isPicked) // from everyone, so a filter never drops a selection
  const byPlace = all.filter((m) => (!get('location') || m.candidate.location === get('location')) && m.candidate.experience >= (Number(get('minExp')) || 0))
  const inTab = (m: RankedMatch, tab: string) => !tab || (tab === 'selected' ? isPicked(m) : fitOf(m.score) === FITS[tab])
  const rows = byPlace.filter((m) => inTab(m, get('fit')))
    .sort((a, b) => (get('sort') === 'experience' ? b.candidate.experience - a.candidate.experience : b.score - a.score))

  const run = useMutation({
    mutationFn: () => runMatching(jdId),
    onSuccess: (n) => {
      toast.success(!n ? 'Everything is already ranked' : sample ? `Mock matching scored ${n} new candidate(s)` : `Ranking ${n} resume(s)…`)
      qc.invalidateQueries()
    },
    onError: (e) => toast.error(e.message),
  })
  const mark = (id: string, on: boolean) => qc.setQueryData<Awaited<ReturnType<typeof listMatches>>>(key,
    (d) => d && { ...d, items: d.items.map((m) => (m.candidateId === id ? { ...m, selected: on } : m)) })
  const select = useMutation({
    mutationKey: ['select', jdId],
    scope: { id: `select-${jdId}` }, // one at a time, so a quick tick and untick arrive in that order
    mutationFn: ({ id, on }: { id: string; on: boolean }) => selectCandidates(jdId, [id], on),
    onMutate: async ({ id, on }) => { await qc.cancelQueries({ queryKey: key }); mark(id, on) },
    onError: (e, { id, on }) => { mark(id, !on); toast.error(e.message) },
    onSettled: () => { if (qc.isMutating({ mutationKey: ['select', jdId] }) === 1) qc.invalidateQueries() },
  })
  const saving = useIsMutating({ mutationKey: ['select', jdId] }) > 0
  const tick = (id: string, on: boolean) => {
    if (sample) setLocal((p) => (on ? [...p, id] : p.filter((x) => x !== id)))
    else select.mutate({ id, on })
  }
  const exportShortlist = (list: RankedMatch[]) => downloadCsv(`${sample ? 'mock-' : ''}shortlist-${jdId}.csv`, [
    ['Candidate', 'Experience (yrs)', 'Location', 'Score', 'Fit', 'Mandatory'],
    ...list.map((m) => [m.candidate.name, m.candidate.experience, m.candidate.location, m.score, fitOf(m.score), m.mandatory]),
  ])
  const next = `Next: format & optimize`

  return (
    <>
      <PageHeader title="Ranking & selection"
        sub={data ? <>{data.jd.id} · {data.jd.title} · {data.scored} ranked {sample && <MockScore />}</> : 'Ranked candidates per job description.'}
        actions={data?.jd.status === 'Active' && <Button variant="outline" onClick={() => run.mutate()} disabled={run.isPending}>{sample ? 'Run matching (Mock)' : 'Rank again'}</Button>} />
      <JdPeople jdId={jdId} />
      {data && !sample && (
        <div className="mb-3 grid gap-2 text-sm empty:hidden">
          {data.pending > 0 && <p role="status" className="rounded-lg bg-[#eef4fd] px-4 py-2">Working on {data.pending} resume(s)…</p>}
          {data.stale + data.unranked > 0 && (
            <p className="rounded-lg bg-amber-100 px-4 py-2">
              {data.stale > 0 && `${data.stale} score(s) are out of date because the job changed. `}
              {data.unranked > 0 && `${data.unranked} resume(s) are not ranked yet. `}
              {data.jd.status === 'Active' ? 'Use “Rank again”.' : data.jd.status === 'Closed' ? 'Reopen the job to rank.' : 'To rank, open the job and click Next.'}
            </p>
          )}
          {data.failed.length > 0 && (
            <ul className="rounded-lg bg-red-100 px-4 py-2">
              {data.failed.map((f) => <li key={f.id}><TextLink to={`/resumes/${f.id}`}>{f.name}</TextLink> could not be ranked: {f.error}</li>)}
            </ul>
          )}
        </div>
      )}
      <Query query={query} isEmpty={(d) => !d.items.length} empty={
        data && data.jd.status !== 'Active'
          ? <Empty text={data.jd.status === 'Closed' ? `${jdId} is closed. Reopen it to rank.` : `${jdId} is not started yet. Open it and click Next.`}><Link to={`/jds/${jdId}`} className={buttonClass()}>Open {jdId}</Link></Empty>
          : <Empty text="No candidates are ranked for this job yet. Upload resumes for it and they are ranked automatically.">
            <Link to={`/resumes?tab=upload&jd=${jdId}`} className={buttonClass({ variant: 'outline' })}>Upload resumes</Link>
          </Empty>
      }>
        {(d) => (
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div role="group" aria-label="Show" className="flex flex-wrap gap-1 rounded-lg bg-muted p-1">
                {[['', 'All'], ...Object.entries(FITS), ['selected', 'Selected']].map(([tab, label]) => (
                  <Button key={tab} type="button" size="sm" variant={get('fit') === tab ? 'default' : 'ghost'} aria-pressed={get('fit') === tab} onClick={() => set('fit', tab)}>
                    {label} ({byPlace.filter((m) => inTab(m, tab)).length})
                  </Button>
                ))}
              </div>
              <div className="flex flex-wrap items-end gap-3">
                <Choice label="Location" value={get('location')} onChange={(v) => set('location', v)} all="Any location" options={d.locations} />
                <Choice label="Min experience" value={get('minExp')} onChange={(v) => set('minExp', v)} all="Any"
                  options={['5', '7', '9'].map((v) => ({ value: v, label: `${v}+ years` }))} />
                <Choice label="Sort by" value={get('sort') || 'score'} onChange={(v) => set('sort', v)} options={[{ value: 'score', label: 'Score' }, { value: 'experience', label: 'Experience' }]} />
              </div>
            </div>
            <Card className="p-0">
              <Table>
                <TableHeader><TableRow>
                  <TableHead className="w-10"><span className="sr-only">Select</span></TableHead><TableHead>Candidate</TableHead><TableHead>Location</TableHead>
                  <TableHead>Experience</TableHead><TableHead>Fit</TableHead><TableHead>Gaps</TableHead>
                </TableRow></TableHeader>
                <TableBody>{rows.map((m) => (
                  <TableRow key={m.candidateId} data-state={isPicked(m) ? 'selected' : undefined}>
                    <TableCell><Checkbox aria-label={`Select ${m.candidate.name}`} checked={isPicked(m)} onCheckedChange={(v) => tick(m.candidateId, v === true)} /></TableCell>
                    <TableCell><TextLink to={`/matching/${jdId}/${m.candidateId}`}>{m.candidate.name}</TextLink><div className="text-xs text-muted-foreground">{m.candidate.role}</div></TableCell>
                    <TableCell>{m.candidate.location}</TableCell>
                    <TableCell>{m.candidate.experience ? `${m.candidate.experience} yrs` : '—'}</TableCell>
                    <TableCell>
                      <Status value={fitOf(m.score)} /><span className="ml-2 font-semibold">{m.score}%</span>
                      {m.stale && <div className="text-xs text-amber-700">out of date</div>}
                    </TableCell>
                    <TableCell className="max-w-80 truncate text-muted-foreground" title={m.gaps.join(', ')}>{m.gaps.join(', ') || 'None'}</TableCell>
                  </TableRow>
                ))}</TableBody>
              </Table>
              {!rows.length && (
                <div className="flex flex-col items-center gap-2 p-6 text-sm text-muted-foreground">
                  No candidates in this view.
                  <Button variant="outline" size="sm" onClick={() => setParams({}, { replace: true })}>Show all</Button>
                </div>
              )}
              <p className="border-t px-4 py-2 text-xs text-muted-foreground">Showing {rows.length} of {d.scored}{sample ? ' sample profiles' : ''}. The score is advisory; the recruiter decides.</p>
            </Card>
            <Card className="sticky bottom-3 z-10 flex-row flex-wrap items-center justify-end gap-2 p-3 shadow-md">
              <span role="status" className="mr-auto text-sm font-medium">{chosen.length} selected</span>
              <Button variant="outline" disabled={chosen.length < 2} onClick={() => setComparing(true)}>Compare</Button>
              {canExport && <Button variant="outline" disabled={!chosen.length && !rows.length} onClick={() => exportShortlist(chosen.length ? chosen : rows)}>Export shortlist</Button>}
              {!sample && (chosen.length && !saving
                ? <Link to={`/format/${jdId}`} className={buttonClass()}>{next}</Link>
                : <Button disabled>{next}</Button>)}
            </Card>
          </div>
        )}
      </Query>
      <Dialog open={comparing} onOpenChange={setComparing}>
        <DialogContent className="max-h-[80vh] overflow-auto sm:max-w-3xl">
          <DialogHeader><DialogTitle>Compare candidates</DialogTitle><DialogDescription>{sample ? 'Mock scores' : 'Scores'} for {jdId}.</DialogDescription></DialogHeader>
          <Table>
            <TableHeader><TableRow><TableHead>Category</TableHead>{chosen.map((m) => <TableHead key={m.candidateId}>{m.candidate.name}</TableHead>)}</TableRow></TableHeader>
            <TableBody>
              <TableRow><TableCell>Overall</TableCell>{chosen.map((m) => <TableCell key={m.candidateId} className="font-semibold">{m.score}%</TableCell>)}</TableRow>
              {CATEGORIES.map(([k, label]) => <TableRow key={k}><TableCell>{label}</TableCell>{chosen.map((m) => <TableCell key={m.candidateId}>{m.scores[k] === null ? 'Not asked' : `${m.scores[k]}%`}</TableCell>)}</TableRow>)}
              <TableRow><TableCell>Mandatory</TableCell>{chosen.map((m) => <TableCell key={m.candidateId}><Status value={m.mandatory} /></TableCell>)}</TableRow>
            </TableBody>
          </Table>
        </DialogContent>
      </Dialog>
    </>
  )
}

export function MatchDetail() {
  const { jdId = '', candidateId = '' } = useParams()
  const query = useQuery({ queryKey: ['match', jdId, candidateId], queryFn: () => getMatch(jdId, candidateId) })
  const [source, setSource] = useState<Evidence | null>(null)
  const go = useNavigate()
  const qc = useQueryClient()
  const optimize = useMutation({
    mutationFn: () => createResume(jdId, candidateId),
    onSuccess: (id) => { qc.invalidateQueries(); go(`/optimization/${id}`) },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Query query={query}>
      {(m) => (
        <>
          <PageHeader title={m.candidate.name}
            sub={<>{jdId} | {m.jd.title} | Current role: {m.candidate.role} · {m.candidate.location || 'Location unknown'} · {m.candidate.experience ? `${m.candidate.experience} yrs` : 'experience unknown'} {m.jd.sample && <MockScore />}</>}
            actions={<>
              <Link to={`/matching/${jdId}`} className={buttonClass({ variant: 'ghost' })}>All candidates</Link>
              <Link to={`/resumes/${candidateId}`} className={buttonClass({ variant: 'outline' })}>View candidate</Link>
              {m.jd.sample && <Link to={`/matching/${jdId}/${candidateId}/validation`} className={buttonClass({ variant: 'outline' })}>Validation issues ({m.openIssues} open)</Link>}
              {!m.jd.sample ? null : m.resumeId
                ? <Link to={`/optimization/${m.resumeId}`} className={buttonClass()}>Open optimized resume</Link>
                : <Button onClick={() => optimize.mutate()} disabled={optimize.isPending}>Optimize resume</Button>}
            </>} />
          <div className="grid gap-4">
            <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
              <Card className="items-center justify-center gap-2 bg-[#eef4fd] p-5">
                <span className="text-4xl font-bold text-sidebar">{m.score}%</span>
                <Status value={fitOf(m.score)} />
                <span className="text-xs text-muted-foreground">Mandatory skills: <Status value={m.mandatory} /></span>
                {m.confidence && <span className="text-xs text-muted-foreground">Confidence: {m.confidence}</span>}
              </Card>
              <Panel title="Category score breakdown">
                {CATEGORIES.map(([k, label, color]) => <Bar key={k} label={label} value={m.scores[k] ?? 0} text={m.scores[k] === null ? '—' : `${m.scores[k]}%`} color={color} />)}
              </Panel>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Matched requirements">
                <ul className="grid gap-1.5 text-sm">{m.evidence.filter((e) => e.state === 'matched').map((e) => <li key={e.skill}>✓ {e.skill}</li>)}</ul>
              </Panel>
              <Panel title="Gaps and mandatory checks">
                <ul className="grid gap-1.5 text-sm">
                  <li>{m.mandatory === 'Pass' ? '✓' : '!'} Mandatory skills: {m.mandatory.toUpperCase()}</li>
                  {m.gaps.map((g) => <li key={g}>! {g}</li>)}
                </ul>
              </Panel>
            </div>
            <Panel title="Evidence">
              <Table>
                <TableHeader><TableRow><TableHead>Requirement</TableHead><TableHead>Result</TableHead><TableHead>Resume evidence</TableHead></TableRow></TableHeader>
                <TableBody>{m.evidence.map((e) => (
                  <TableRow key={e.skill}>
                    <TableCell className="max-w-80 font-medium whitespace-normal">{e.skill}{e.kind && <div className="text-xs font-normal text-muted-foreground capitalize">{e.kind}</div>}</TableCell>
                    <TableCell><Status value={e.state} label={e.state === 'missing' ? 'Not evidenced' : e.state === 'partial' ? 'Partial' : 'Matched'} /></TableCell>
                    <TableCell className="whitespace-normal">
                      {e.snippet ? <button type="button" className="text-left text-primary hover:underline" onClick={() => setSource(e)}>“{e.snippet}”</button> : <span className="text-muted-foreground">{e.state === 'missing' ? 'Not evidenced in the resume' : 'Found when the resume was read'}</span>}
                    </TableCell>
                  </TableRow>
                ))}</TableBody>
              </Table>
            </Panel>
          </div>
          <Dialog open={!!source} onOpenChange={(o) => !o && setSource(null)}>
            <DialogContent className="max-h-[80vh] overflow-y-auto sm:max-w-xl">
              <DialogHeader><DialogTitle>{source?.skill}: source context</DialogTitle><DialogDescription>{m.candidate.fileName}{source?.section && ` · ${source.section} section`}</DialogDescription></DialogHeader>
              {source && <Highlight text={source.section ? m.candidate.original[source.section] : m.text} mark={source.snippet} />}
            </DialogContent>
          </Dialog>
        </>
      )}
    </Query>
  )
}

function Highlight({ text, mark }: { text: string; mark: string }) {
  const at = text.indexOf(mark)
  return (
    <p className="text-sm whitespace-pre-line">
      {at < 0 ? text : <>{text.slice(0, at)}<mark className="bg-amber-200">{mark}</mark>{text.slice(at + mark.length)}</>}
    </p>
  )
}

export function Validation() {
  const { jdId = '', candidateId = '' } = useParams()
  const query = useQuery({ queryKey: ['issues', jdId, candidateId], queryFn: () => listIssues(jdId, candidateId) })
  const go = useNavigate()
  const qc = useQueryClient()
  const optimize = useMutation({
    mutationFn: () => createResume(jdId, candidateId),
    onSuccess: (id) => { qc.invalidateQueries(); go(`/optimization/${id}`) },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Query query={query}>
      {({ candidate, issues, resumeId }) => {
        const count = (s: string) => issues.filter((i) => i.severity === s).length
        const open = issues.filter((i) => i.resolution === 'Open').length
        const next = resumeId
          ? <Link to={`/optimization/${resumeId}`} className={buttonClass()}>Continue to optimization</Link>
          : <Button onClick={() => optimize.mutate()} disabled={optimize.isPending}>Optimize resume</Button>
        return (
          <>
            <PageHeader title="Candidate quality review" sub={<>{candidate.name} | {candidateId} | {jdId} <Mock>Mock analysis</Mock></>}
              actions={<><Link to={`/matching/${jdId}/${candidateId}`} className={buttonClass({ variant: 'ghost' })}>Back to match</Link>{next}</>} />
            {issues.length === 0 ? <Empty text="No issues were found for this candidate." /> : (
              <div className="grid gap-3">
                <p className="rounded-xl bg-[#eef4fd] px-5 py-4 text-sm font-semibold text-sidebar">
                  {issues.length} issues identified • {count('High')} high • {count('Medium')} medium • {count('Low')} low • {open} open
                </p>
                {issues.map((i) => <IssueCard key={i.id} issue={i} resumeId={resumeId} />)}
              </div>
            )}
          </>
        )
      }}
    </Query>
  )
}

function IssueCard({ issue: i, resumeId }: { issue: Issue; resumeId?: string }) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState(i.note)
  const [assignee, setAssignee] = useState(i.assignedTo)
  const { name } = useRole()
  const qc = useQueryClient()
  const done = () => qc.invalidateQueries()
  const onError = (e: Error) => toast.error(e.message)
  const resolve = useMutation({ mutationFn: (r: Resolution) => resolveIssue(i.id, r, note, name), onSuccess: done, onError })
  const assign = useMutation({ mutationFn: () => assignFollowUp(i.id, assignee.trim(), name), onSuccess: () => { toast.success('Follow-up assigned'); done() }, onError })
  return (
    <Card className="gap-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Status value={i.severity} label={i.severity.toUpperCase()} />
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold text-sidebar">{i.title}</h3>
          <p className="text-sm text-muted-foreground">{i.detail}</p>
        </div>
        <span className="text-sm font-medium text-primary">{i.action}</span>
        <Status value={i.resolution} />
        <Button variant="outline" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Review'}</Button>
      </div>
      {open && (
        <div className="grid gap-3 border-t pt-3 text-sm">
          <div><h4 className="text-xs font-semibold text-muted-foreground uppercase">Original text · {i.section} (read-only)</h4><p className="whitespace-pre-line">{i.originalText}</p></div>
          <div><h4 className="text-xs font-semibold text-muted-foreground uppercase">Recommendation <Mock>AI-generated · Mock</Mock></h4><p>{i.suggestion}</p></div>
          <div className="grid gap-1.5">
            <Label htmlFor={`note-${i.id}`}>Note or edited text (a reason is required to dismiss)</Label>
            <Textarea id={`note-${i.id}`} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <div className="flex flex-wrap gap-2">
            {i.severity === 'Low'
              ? <Button onClick={() => resolve.mutate('Corrected')}>Accept suggestion</Button>
              : <>
                <Button onClick={() => resolve.mutate('Confirmed')}>Mark verified</Button>
                <Button variant="outline" disabled={!note.trim()} onClick={() => resolve.mutate('Corrected')}>Mark corrected</Button>
              </>}
            <Button variant="outline" disabled={!note.trim()} onClick={() => resolve.mutate('Dismissed')}>Dismiss with reason</Button>
            {i.resolution !== 'Open' && <Button variant="ghost" onClick={() => resolve.mutate('Open')}>Reopen</Button>}
          </div>
          {i.severity === 'Low' && i.resolution === 'Corrected' && resumeId && (
            <p>The wording is now offered in the <TextLink to={`/optimization/${resumeId}`}>resume builder</TextLink>. Nothing is changed until you save it there.</p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label={`Assign follow-up for ${i.title}`} placeholder="Recruiter to follow up" value={assignee} onChange={(e) => setAssignee(e.target.value)} className="w-64" />
            <Button variant="outline" disabled={!assignee.trim() || assign.isPending} onClick={() => assign.mutate()}>Assign follow-up</Button>
          </div>
          {i.history.length > 0 && (
            <ul className="text-xs text-muted-foreground">{i.history.map((h, n) => <li key={n}>{when(h.at)} · {h.by} · {h.what}</li>)}</ul>
          )}
        </div>
      )}
    </Card>
  )
}
