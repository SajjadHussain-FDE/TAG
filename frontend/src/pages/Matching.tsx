import { useState } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { buttonClass, Bar, Choice, downloadCsv, Empty, Mock, PageHeader, Panel, Query, Status, TextLink, useRole, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  assignFollowUp, createResume, getMatch, listIssues, listMatches, listScoredJds, resolveIssue, runFormatting, runMatching, selectCandidates,
  type Category, type Evidence, type Issue, type MatchQuery, type RankedMatch, type Resolution,
} from '@/services'

const CATEGORIES: [Category, string, string][] = [
  ['technical', 'Technical skills', '#2266be'], ['experience', 'Experience', '#2aa7bc'], ['responsibilities', 'Responsibilities', '#7054bf'],
  ['domain', 'Domain', '#1a9662'], ['education', 'Education', '#2266be'], ['certifications', 'Certifications', '#e09522'],
]
const bandLabel = (s: number) => (s > 85 ? 'Excellent match' : s >= 70 ? 'Good match' : s >= 50 ? 'Partial match' : 'Weak match')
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
  const go = useNavigate()
  const qc = useQueryClient()
  const { canExport } = useRole()
  const [picked, setPicked] = useState<string[]>([])
  const [comparing, setComparing] = useState(false)
  const get = (k: string) => params.get(k) ?? ''
  const q: MatchQuery = {
    band: get('band') as MatchQuery['band'], mandatoryOnly: get('pass') === '1', location: get('location'),
    minExp: Number(get('minExp')) || 0, sort: get('sort') === 'experience' ? 'experience' : 'score',
  }
  const set = (key: string, value: string) => setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  const jds = useQuery({ queryKey: ['scored-jds', jdId], queryFn: () => listScoredJds(jdId) })
  const query = useQuery({
    queryKey: ['matches', jdId, q], queryFn: () => listMatches(jdId, q), placeholderData: keepPreviousData,
    refetchInterval: (s) => (s.state.data?.pending ? 3000 : false),
  })
  const run = useMutation({
    mutationFn: () => runMatching(jdId),
    onSuccess: (n) => {
      toast.success(!n ? 'Everything is already ranked' : data?.jd.sample ? `Mock matching scored ${n} new candidate(s)` : `Ranking ${n} resume(s)…`)
      qc.invalidateQueries()
    },
    onError: (e) => toast.error(e.message),
  })
  const data = query.data
  const selectedView = get('view') === 'selected'
  const rows = data?.items.filter((m) => !selectedView || m.selected) ?? []
  const chosen = rows.filter((m) => picked.includes(m.candidateId))
  const select = useMutation({
    mutationFn: (selected: boolean) => selectCandidates(jdId, chosen.map((m) => m.candidateId), selected),
    onSuccess: (_, selected) => {
      setPicked([])
      qc.invalidateQueries()
      if (selected) {
        runFormatting(jdId).catch(() => {}) // a head start; step 6 asks again and shows any problem
        go(`/matching/${jdId}?view=selected`)
      }
    },
    onError: (e) => toast.error(e.message),
  })
  const exportShortlist = (rows: RankedMatch[]) => downloadCsv(`${data?.jd.sample ? 'mock-' : ''}shortlist-${jdId}.csv`, [
    ['Candidate', 'Experience (yrs)', 'Location', 'Score', 'Mandatory'],
    ...rows.map((m) => [m.candidate.name, m.candidate.experience, m.candidate.location, m.score, m.mandatory]),
  ])
  return (
    <>
      <PageHeader title={selectedView ? 'Selected candidates' : 'AI ranking'}
        sub={data ? <>{data.jd.id} | {data.jd.title} | version {data.jd.version} | {data.scored} candidates ranked {data.jd.sample && <MockScore />}</> : 'Ranked candidates per job description.'}
        actions={<>
          {data?.jd.status === 'Active' && <Button className="self-end" onClick={() => run.mutate()} disabled={run.isPending}>{data.jd.sample ? 'Run matching (Mock)' : 'Rank again'}</Button>}
          <Choice label="Job description" value={jdId} onChange={(v) => { setPicked([]); go(`/matching/${v}`) }}
            options={(jds.data ?? []).map((j) => ({ value: j.id, label: `${j.id} · ${j.title} (v${j.version})` }))} />
          <Button variant="outline" className="self-end" disabled={chosen.length < 2} onClick={() => setComparing(true)}>Compare ({chosen.length})</Button>
          {canExport && <Button variant="outline" className="self-end" disabled={!data?.items.length} onClick={() => exportShortlist(chosen.length ? chosen : rows)}>Export shortlist</Button>}
          {data && !data.jd.sample && (selectedView
            ? <>
              <Button variant="outline" className="self-end" disabled={!chosen.length || select.isPending} onClick={() => select.mutate(false)}>Remove ({chosen.length})</Button>
              {rows.length > 0 && <Link to={`/format/${jdId}`} className={buttonClass({ className: 'self-end' })}>Next: format & optimize</Link>}
            </>
            : <Button className="self-end" disabled={!chosen.length || select.isPending} onClick={() => select.mutate(true)}>Select ({chosen.length})</Button>)}
        </>} />
      {!selectedView && <div className="mb-3 flex flex-wrap items-end gap-3">
        <Choice label="Score band" value={get('band')} onChange={(v) => set('band', v)} all="All scores"
          options={[{ value: '85', label: 'Above 85%' }, { value: '70', label: '70–85%' }, { value: '50', label: '50–69%' }, { value: '0', label: 'Below 50%' }]} />
        <Choice label="Location" value={get('location')} onChange={(v) => set('location', v)} all="Any location" options={data?.locations ?? []} />
        <Choice label="Min experience" value={get('minExp')} onChange={(v) => set('minExp', v)} all="Any"
          options={['5', '7', '9'].map((v) => ({ value: v, label: `${v}+ years` }))} />
        <Choice label="Sort by" value={q.sort!} onChange={(v) => set('sort', v)} options={[{ value: 'score', label: 'Score' }, { value: 'experience', label: 'Experience' }]} />
        <label className="flex h-8 items-center gap-2 text-sm">
          <Checkbox checked={q.mandatoryOnly} onCheckedChange={(v) => set('pass', v === true ? '1' : '')} /> Mandatory pass only
        </label>
      </div>}
      {data && !data.jd.sample && (
        <div className="mb-3 grid gap-2 text-sm empty:hidden">
          {data.pending > 0 && <p role="status" className="rounded-lg bg-[#eef4fd] px-4 py-2">Working on {data.pending} resume(s)…</p>}
          {data.stale + data.unranked > 0 && (
            <p className="rounded-lg bg-amber-100 px-4 py-2">
              {data.stale > 0 && `${data.stale} score(s) are out of date because the job changed. `}
              {data.unranked > 0 && `${data.unranked} resume(s) are not ranked yet. `}
              {data.jd.status === 'Active' ? 'Use “Rank again”.' : 'Activate the job to rank.'}
            </p>
          )}
          {data.failed.length > 0 && (
            <ul className="rounded-lg bg-red-100 px-4 py-2">
              {data.failed.map((f) => <li key={f.id}><TextLink to={`/resumes/${f.id}`}>{f.name}</TextLink> could not be ranked: {f.error}</li>)}
            </ul>
          )}
        </div>
      )}
      <Query query={query} isEmpty={() => !rows.length} empty={
        selectedView
          ? <Empty text="Nobody is selected yet. Tick the best candidates in the ranking and press Select."><Link to={`/matching/${jdId}`} className={buttonClass()}>Go to ranking</Link></Empty>
          : data?.scored
          ? <Empty text="No candidates match these filters."><Button variant="outline" onClick={() => setParams({}, { replace: true })}>Clear filters</Button></Empty>
          : data && data.jd.status !== 'Active'
            ? <Empty text={`${jdId} is ${data.jd.status}. Activate it to run matching.`}><Link to={`/jds/${jdId}`} className={buttonClass()}>Open {jdId}</Link></Empty>
            : <Empty text="No candidates are ranked for this job yet. Upload resumes for it and they are ranked automatically.">
              <Link to={`/resumes?tab=upload&jd=${jdId}`} className={buttonClass({ variant: 'outline' })}>Upload resumes</Link>
            </Empty>
      }>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead className="w-10"><span className="sr-only">Select</span></TableHead><TableHead>Candidate</TableHead><TableHead>Location</TableHead>
                <TableHead>Experience</TableHead><TableHead>Score</TableHead><TableHead>Confidence</TableHead><TableHead>Mandatory</TableHead><TableHead>Gaps</TableHead>
              </TableRow></TableHeader>
              <TableBody>{rows.map((m) => (
                <TableRow key={m.candidateId}>
                  <TableCell>
                    <Checkbox aria-label={`Select ${m.candidate.name}`} checked={picked.includes(m.candidateId)}
                      onCheckedChange={(v) => setPicked(v === true ? [...picked, m.candidateId] : picked.filter((x) => x !== m.candidateId))} />
                  </TableCell>
                  <TableCell><TextLink to={`/matching/${jdId}/${m.candidateId}`}>{m.candidate.name}</TextLink>{m.selected && !selectedView && <span className="ml-2"><Status value="Pass" label="Selected" /></span>}<div className="text-xs text-muted-foreground">{m.candidate.role}</div></TableCell>
                  <TableCell>{m.candidate.location}</TableCell>
                  <TableCell>{m.candidate.experience ? `${m.candidate.experience} yrs` : '—'}</TableCell>
                  <TableCell className="font-semibold">{m.score}%{m.stale && <div className="text-xs font-normal text-amber-700">out of date</div>}</TableCell>
                  <TableCell>{m.confidence ?? '—'}</TableCell>
                  <TableCell><Status value={m.mandatory} /></TableCell>
                  <TableCell className="max-w-72 truncate text-muted-foreground" title={m.gaps.join(', ')}>{m.gaps.join(', ') || 'None'}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
            <p className="border-t px-4 py-2 text-xs text-muted-foreground">Showing {rows.length} of {d.scored}{d.jd.sample ? ' sample profiles' : ''}. The score is advisory; the recruiter decides.</p>
          </Card>
        )}
      </Query>
      <Dialog open={comparing} onOpenChange={setComparing}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader><DialogTitle>Compare candidates</DialogTitle><DialogDescription>{data?.jd.sample ? 'Mock scores' : 'Scores'} for {jdId}.</DialogDescription></DialogHeader>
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
                <span className="text-4xl font-bold text-[#1a9662]">{m.score}%</span>
                <span className="text-sm font-semibold text-[#1a9662]">{bandLabel(m.score)}</span>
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
