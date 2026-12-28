import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { buttonClass, AMBER, Choice, Confirm, Empty, GREEN, PageHeader, Panel, Query, RED, Status, TextLink, useRole, when } from '@/components/app/kit'
import { DocDialog, type DocView } from '@/components/app/ResumePreview'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { decideSubmission, getSubmission, listSubmissions, type Decision, type SubmissionView } from '@/services'

export function Inbox() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const [skip, setSkip] = useState(0)
  const query = useQuery({ queryKey: ['submissions', status, skip], queryFn: () => listSubmissions({ status, skip }) })
  const { canDecide } = useRole()
  return (
    <>
      <PageHeader title="Approvals" sub={canDecide ? 'Submissions waiting for your decision and past decisions.' : 'Track your submissions. Only a manager can decide them.'} />
      <Choice label="Status" value={status} all="Any status" options={['Pending', 'Approved', 'Changes requested', 'Rejected', 'Invalidated']} className="mb-3 w-56"
        onChange={(v) => { setSkip(0); setParams(v ? { status: v } : {}, { replace: true }) }} />
      <Query query={query} isEmpty={(d) => !d.total} empty={
        <Empty text="No submissions here."><Link to="/optimization" className={buttonClass()}>Go to Optimization</Link></Empty>
      }>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Submission</TableHead><TableHead>Candidate</TableHead><TableHead>JD</TableHead><TableHead>Match</TableHead>
                <TableHead>Submitted</TableHead><TableHead>Status</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.items.map((s) => (
                <TableRow key={s.id}>
                  <TableCell><TextLink to={`/approvals/${s.id}`}>{s.id}</TextLink></TableCell>
                  <TableCell>{s.resume.candidate.name}</TableCell>
                  <TableCell>{s.resume.jd.id} · {s.resume.jd.title}</TableCell>
                  <TableCell>{s.resume.initialScore}%</TableCell>
                  <TableCell>{s.submittedBy} · {when(s.submittedAt)}</TableCell>
                  <TableCell><Status value={s.status} /></TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
            <Pager total={d.total} skip={d.skip} limit={d.limit} onSkip={setSkip} />
          </Card>
        )}
      </Query>
    </>
  )
}

export function Review() {
  const { submissionId = '' } = useParams()
  const query = useQuery({ queryKey: ['submission', submissionId], queryFn: () => getSubmission(submissionId) })
  return <Query query={query}>{(s) => <Decide key={s.id} sub={s} />}</Query>
}

function Decide({ sub: s }: { sub: SubmissionView }) {
  const r = s.resume
  const { name, canDecide } = useRole()
  const qc = useQueryClient()
  const [comments, setComments] = useState('')
  const [reviewed, setReviewed] = useState(false)
  const [checked, setChecked] = useState(false)
  const [view, setView] = useState<DocView | null>(null)
  const decide = useMutation({
    mutationFn: (d: Decision) => decideSubmission(s.id, d, comments, name),
    onSuccess: (out) => { toast.success(`${out.id}: ${out.status}`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  const pending = s.status === 'Pending'
  const deciding = canDecide && pending
  const done = s.status === 'Approved'
  const item = (label: string, value: boolean, set?: (v: boolean) => void) => (
    <label className="flex items-center gap-2 text-sm">
      <Checkbox checked={value} disabled={!set} onCheckedChange={(v) => set?.(v === true)} /> {label}
    </label>
  )
  const link = (label: string, v: DocView) => <button type="button" className="font-medium text-primary hover:underline" onClick={() => setView(v)}>{label}</button>
  return (
    <>
      <PageHeader title={pending ? 'Pending manager approval' : 'Submission review'}
        sub={`Submission: ${s.id} | Candidate: ${r.candidate.name} | Version ${s.resumeVersion} | Checksum ${s.checksum}`}
        actions={<><Status value={s.status} /><Link to="/approvals" className={buttonClass({ variant: 'ghost' })}>All approvals</Link></>} />
      <div className="grid gap-4">
        {r.version !== s.resumeVersion && (
          <p className="rounded-lg bg-amber-50 px-4 py-2 text-sm text-amber-900">
            The resume changed after this submission (now version {r.version}). The documents below show the latest version.
          </p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#eef4fd] px-5 py-4">
          <span className="font-semibold text-sidebar">JD: <TextLink to={`/jds/${r.jdId}`}>{r.jd.title}</TextLink></span>
          <span className="flex items-center gap-2 text-sm">
            <span className="rounded-md bg-green-100 px-3 py-1 font-semibold text-green-800">{r.initialScore}% MATCH</span>
            Mandatory: <Status value={r.mandatory} />
          </span>
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="Review checklist">
            {item('Original resume available', true)}
            {item('JD match and gaps reviewed', done || reviewed, deciding ? setReviewed : undefined)}
            {item(s.openFactualIssues ? `Factual flags resolved (${s.openFactualIssues} still open)` : 'Factual flags resolved', !s.openFactualIssues)}
            {item('Optimized resume checked', done || checked, deciding ? setChecked : undefined)}
            <TextLink to={`/matching/${r.jdId}/${r.candidateId}`}>Review match and evidence</TextLink>
          </Panel>
          <Panel title="Document comparison">
            <p className="flex flex-wrap gap-3 text-sm">{link('Open original', 'original')}{link('Open optimized', 'optimized')}{link('Compare side by side and view change summary', 'compare')}</p>
          </Panel>
        </div>
        {s.decision && (
          <Panel title="Decision">
            <p className="text-sm"><b>{s.status === 'Invalidated' ? 'Approval withdrawn after a later edit' : s.status}</b> · {s.decision.by} · {when(s.decision.at)}</p>
            <p className="text-sm text-muted-foreground">{s.decision.comments || 'No comments.'}</p>
          </Panel>
        )}
        {deciding && (
          <>
            <div className="grid gap-1.5">
              <Label htmlFor="comments">Manager comments (required to reject or request changes)</Label>
              <Textarea id="comments" className="bg-card" value={comments} onChange={(e) => setComments(e.target.value)} placeholder="Enter approval observations or modification requests..." />
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <Confirm trigger="Reject" className={RED} disabled={!comments.trim() || decide.isPending} title={`Reject ${s.id}?`} text="The resume goes back to the recruiter as rejected." confirm="Reject" onConfirm={() => decide.mutate('Rejected')} />
              <Button className={AMBER} disabled={!comments.trim() || decide.isPending} onClick={() => decide.mutate('Changes requested')}>Request changes</Button>
              <Confirm trigger="Approve" className={GREEN} disabled={!reviewed || !checked || !!s.openFactualIssues || decide.isPending} title={`Approve ${s.id}?`} text={`Version ${s.resumeVersion} becomes eligible for PDF generation.`} confirm="Approve" onConfirm={() => decide.mutate('Approved')} />
            </div>
          </>
        )}
        {!canDecide && pending && <p className="text-sm text-muted-foreground">Waiting for a manager to decide. You can follow it here.</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <Link to={`/optimization/${r.id}`} className={buttonClass({ variant: 'outline' })}>Open in resume builder</Link>
          <Link to={`/documents/${r.id}`} className={buttonClass({ variant: r.status === 'Approved' ? 'default' : 'outline' })}>Go to document</Link>
        </div>
      </div>
      <DocDialog resume={r} view={view} onClose={() => setView(null)} />
    </>
  )
}
