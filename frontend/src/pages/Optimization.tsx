import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { buttonClass, Choice, Confirm, Empty, GREEN, Mock, PageHeader, Panel, Query, Status, TextLink, useRole, when } from '@/components/app/kit'
import { DocDialog, ResumeDoc, SECTIONS, type DocView } from '@/components/app/ResumePreview'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { getResume, listResumes, regenerateSection, saveResume, submitForApproval, TEMPLATES, type Issue, type ResumeText, type ResumeView } from '@/services'

export function ResumeList() {
  const [status, setStatus] = useState('')
  const [skip, setSkip] = useState(0)
  const query = useQuery({ queryKey: ['resumes', status, skip], queryFn: () => listResumes({ status, skip }) })
  return (
    <>
      <PageHeader title="Resume optimization" sub="Customer-aligned resumes in progress." />
      <Choice label="Status" value={status} onChange={(v) => { setSkip(0); setStatus(v) }} all="Any status"
        options={['Draft', 'Pending approval', 'Changes requested', 'Approved', 'Rejected']} className="mb-3 w-56" />
      <Query query={query} isEmpty={(d) => !d.total} empty={
        <Empty text="No optimized resumes here. Start one from a candidate's match."><Link to="/matching" className={buttonClass()}>Go to AI Matching</Link></Empty>
      }>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Candidate</TableHead><TableHead>JD</TableHead><TableHead>Initial score</TableHead><TableHead>Version</TableHead>
                <TableHead>Updated</TableHead><TableHead>Status</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.items.map((r) => (
                <TableRow key={r.id}>
                  <TableCell><TextLink to={`/optimization/${r.id}`}>{r.candidate.name}</TextLink></TableCell>
                  <TableCell>{r.jd.id} · {r.jd.title}</TableCell>
                  <TableCell>{r.initialScore}%</TableCell>
                  <TableCell>v{r.version}</TableCell>
                  <TableCell>{when(r.updatedAt)}</TableCell>
                  <TableCell><Status value={r.status} /></TableCell>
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

export function Builder() {
  const { resumeId = '' } = useParams()
  const query = useQuery({ queryKey: ['resume', resumeId], queryFn: () => getResume(resumeId) })
  return <Query query={query}>{(r) => <Editor key={r.id} resume={r} />}</Query>
}

function Editor({ resume: r }: { resume: ResumeView & { openFactualIssues: number; suggestions: Issue[] } }) {
  const [section, setSection] = useState<keyof ResumeText>('summary')
  const [draft, setDraft] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [instruction, setInstruction] = useState('')
  const [view, setView] = useState<DocView | null>(null)
  const { name } = useRole()
  const go = useNavigate()
  const qc = useQueryClient()
  const onError = (e: Error) => toast.error(e.message)
  const stop = () => { setDraft(null); setConfirmed(false) }

  const save = useMutation({
    mutationFn: (change: Parameters<typeof saveResume>[1]) => saveResume(r.id, change),
    onSuccess: (saved) => { toast.success(`Saved as version ${saved.version}`); stop(); qc.invalidateQueries() },
    onError,
  })
  const regenerate = useMutation({ mutationFn: () => regenerateSection(r.id, section, instruction), onError })
  const submit = useMutation({
    mutationFn: () => submitForApproval(r.id, name),
    onSuccess: (sid) => { toast.success(`Submitted as ${sid}`); qc.invalidateQueries(); go(`/approvals/${sid}`) },
    onError,
  })

  const text = draft ?? r.sections[section]
  const label = SECTIONS.find(([k]) => k === section)![1]
  // Words that are not in the uploaded resume are new facts until a person confirms them.
  const source = r.candidate.original[section].toLowerCase()
  const isNewContent = draft !== null && draft !== r.sections[section] && !source.includes(draft.trim().toLowerCase())
  const locked = r.status === 'Pending approval' || r.status === 'Approved'
  const blocked = draft !== null ? 'Save or cancel your edit first'
    : r.status !== 'Draft' ? (locked ? '' : 'Save a change to start a new draft')
      : r.openFactualIssues ? `Resolve ${r.openFactualIssues} factual issue(s) first` : ''
  const persist = () => save.mutate({ sections: { [section]: text }, confirmed: isNewContent })

  return (
    <>
      <PageHeader title="Resume builder"
        sub={<>Candidate: {r.candidate.name} | {r.jd.id} | Initial score: {r.initialScore}% | Optimized score: {r.optimizedScore}% <Mock>Mock score</Mock></>}
        actions={<>
          <Status value={r.status} /><span className="text-sm text-muted-foreground">v{r.version}</span>
          <Link to={`/matching/${r.jdId}/${r.candidateId}`} className={buttonClass({ variant: 'ghost' })}>Match</Link>
          <Link to={`/matching/${r.jdId}/${r.candidateId}/validation`} className={buttonClass({ variant: 'outline' })}>Validation issues</Link>
          {r.status === 'Approved' && <Link to={`/documents/${r.id}`} className={buttonClass()}>Generate PDF</Link>}
          {r.submissionId && <Link to={`/approvals/${r.submissionId}`} className={buttonClass({ variant: 'outline' })}>View {r.submissionId}</Link>}
        </>} />
      {locked && (
        <p className="mb-3 rounded-lg bg-amber-50 px-4 py-2 text-sm text-amber-900">
          This version is {r.status === 'Approved' ? 'approved' : 'waiting for approval'}. Saving a change creates a new draft and withdraws {r.status === 'Approved' ? 'the approval' : 'the submission'}.
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-[20rem_1fr]">
        <Panel title="Resume sections" className="content-start">
          {SECTIONS.map(([k, l]) => (
            <Button key={k} variant="outline" aria-pressed={section === k} disabled={draft !== null && section !== k}
              className={`justify-start ${section === k ? 'border-primary bg-[#eef4fd] text-primary' : ''}`}
              onClick={() => { setSection(k); regenerate.reset() }}>{l}</Button>
          ))}
          <Choice label="Selected template" value={r.template} onChange={(template) => {
            if (!locked || confirm('Changing the template withdraws the approval or submission of this version. Continue?')) save.mutate({ template })
          }} options={TEMPLATES} />
        </Panel>
        <Panel title="Live document preview" actions={<span className="text-xs text-muted-foreground">{label}: {r.markers[section]}</span>}>
          <ResumeDoc name={r.candidate.name} title={r.jd.title} text={{ ...r.sections, [section]: text }} />
          {draft === null && r.suggestions.filter((i) => i.section === section).map((i) => (
            <div key={i.id} className="grid justify-items-start gap-2 rounded-lg bg-[#eef4fd] p-3 text-sm">
              <span className="font-semibold">Accepted suggestion <Mock>AI-generated · Mock</Mock></span>
              <p>{i.suggestion}</p>
              <Button size="sm" onClick={() => setDraft(i.suggestion)}>Use in editor</Button>
            </div>
          ))}
          {draft !== null && (
            <div className="grid gap-2">
              <Label htmlFor="editor">Edit {label}</Label>
              <Textarea id="editor" autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} />
              {isNewContent && (
                <label className="flex items-center gap-2 text-sm">
                  <Checkbox checked={confirmed} onCheckedChange={(v) => setConfirmed(v === true)} />
                  I confirm every new skill, date, employer and figure here was verified with the candidate
                </label>
              )}
              <div className="flex flex-wrap gap-2">
                {locked
                  ? <Confirm trigger="Save draft" title="Withdraw and save?" text="The approval or submission belongs to the current version and will be withdrawn."
                    disabled={(isNewContent && !confirmed) || draft === r.sections[section] || save.isPending} onConfirm={persist} />
                  : <Button disabled={(isNewContent && !confirmed) || draft === r.sections[section] || save.isPending} onClick={persist}>Save draft</Button>}
                <Button variant="ghost" onClick={stop}>Cancel</Button>
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {draft === null && <Button onClick={() => setDraft(r.sections[section])}>Edit content</Button>}
            <Button className={GREEN} onClick={() => setView('compare')}>Compare</Button>
            <Button variant="outline" onClick={() => setView('optimized')}>Preview DOCX</Button>
          </div>
          <div className="grid gap-2 border-t pt-3">
            <div className="flex flex-wrap gap-2">
              <Input aria-label={`Instruction for ${label}`} placeholder={`Instruction for ${label}, e.g. emphasise Spring Boot`} value={instruction} onChange={(e) => setInstruction(e.target.value)} className="min-w-0 flex-1" />
              <Button variant="outline" disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>Regenerate section</Button>
            </div>
            {regenerate.data && (
              <div className="grid gap-2 rounded-lg bg-[#eef4fd] p-3 text-sm">
                <span><Mock>Mock suggestion</Mock> The mock ignores the instruction and offers the source resume text.</span>
                <p className="whitespace-pre-line">{regenerate.data.text || '—'}</p>
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => { setDraft(regenerate.data.text); regenerate.reset() }}>Use in editor</Button>
                  <Button size="sm" variant="ghost" onClick={() => regenerate.reset()}>Discard</Button>
                </div>
              </div>
            )}
          </div>
        </Panel>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
        {blocked && <span className="text-sm text-muted-foreground">{blocked}.</span>}
        <Confirm trigger="Submit for review" className={GREEN} disabled={r.status !== 'Draft' || !!blocked || submit.isPending}
          title="Submit for manager approval?" text={`Version ${r.version} of ${r.candidate.name}'s resume will be sent for review.`} confirm="Submit" onConfirm={() => submit.mutate()} />
      </div>
      <DocDialog resume={r} view={view} onClose={() => setView(null)} />
    </>
  )
}
