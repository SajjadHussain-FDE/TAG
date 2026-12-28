import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { buttonClass, Empty, GREEN, Mock, PageHeader, Panel, Query, Status, TextLink, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { generatePdf, getDocument, listDocuments, type DocumentView, type PdfOptions } from '@/services'

export function DocumentList() {
  const [skip, setSkip] = useState(0)
  const query = useQuery({ queryKey: ['documents', skip], queryFn: () => listDocuments({ skip }) })
  return (
    <>
      <PageHeader title="Approved resume documents" sub="Only manager-approved versions are eligible for PDF generation." />
      <Query query={query} isEmpty={(d) => !d.total} empty={
        <Empty text="No documents yet."><Link to="/approvals" className={buttonClass()}>Go to Approvals</Link></Empty>
      }>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Candidate</TableHead><TableHead>Customer / JD</TableHead><TableHead>Status</TableHead><TableHead>PDF</TableHead><TableHead>Action</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.items.map(({ resume: r, pdf }) => (
                <TableRow key={r.id}>
                  <TableCell className="font-medium">{r.candidate.name}</TableCell>
                  <TableCell>{r.jd.customer} · {r.jd.title}</TableCell>
                  <TableCell><Status value={r.status} /></TableCell>
                  <TableCell>{pdf ? `${pdf.id} · v${pdf.version}` : 'Not created'}</TableCell>
                  <TableCell>
                    {r.status === 'Approved'
                      ? <Link to={`/documents/${r.id}`} className={buttonClass({ size: 'sm' })}>{pdf ? 'Open record' : 'Generate PDF'}</Link>
                      : <span className="flex items-center gap-2"><Button size="sm" disabled>Generate PDF</Button><TextLink to={`/optimization/${r.id}`}>Open resume</TextLink></span>}
                  </TableCell>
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

export function GeneratePdf() {
  const { resumeId = '' } = useParams()
  const query = useQuery({ queryKey: ['document', resumeId], queryFn: () => getDocument(resumeId) })
  return <Query query={query}>{(d) => <Generate key={resumeId} doc={d} />}</Query>
}

const OPTIONS: [keyof PdfOptions, string][] = [
  ['branding', 'Include corporate branding and footer'], ['pageNumbers', 'Include page numbers'],
  ['store', 'Store PDF in approved candidate repository'], ['notify', 'Notify recruiter and authorized stakeholders'],
]

function Generate({ doc: { resume: r, fileName, approvalVersion, pdf } }: { doc: DocumentView }) {
  const [options, setOptions] = useState<PdfOptions>(pdf?.options ?? { branding: true, pageNumbers: true, store: true, notify: true })
  const qc = useQueryClient()
  const generate = useMutation({
    mutationFn: () => generatePdf(r.id, options),
    onSuccess: (p) => { toast.success(`${p.id} recorded (Mock)`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  const approved = r.status === 'Approved'
  return (
    <>
      <PageHeader title="Approved resume documents" sub="Only manager-approved versions are eligible for PDF generation."
        actions={<Link to="/documents" className={buttonClass({ variant: 'ghost' })}>All documents</Link>} />
      <div className="grid gap-4">
        <p className="rounded-xl bg-[#eef4fd] px-5 py-4 text-sm font-semibold text-sidebar">
          {approved ? 'Approved resume' : 'Resume'}: {r.candidate.name} | {r.jd.customer} | {r.jd.title}
        </p>
        <Panel>
          <div className="grid gap-1.5">
            <Label htmlFor="file">File naming convention</Label>
            <Input id="file" readOnly value={fileName} />
          </div>
          <fieldset className="grid gap-2">
            <legend className="mb-2 font-semibold text-sidebar">Document options</legend>
            {OPTIONS.map(([k, label]) => (
              <label key={k} className="flex items-center gap-2 text-sm">
                <Checkbox checked={options[k]} disabled={!approved || !!pdf} onCheckedChange={(v) => setOptions({ ...options, [k]: v === true })} /> {label}
              </label>
            ))}
          </fieldset>
          <div className="flex justify-end">
            <Button className={GREEN} disabled={!approved || !!pdf || generate.isPending} onClick={() => generate.mutate()}>
              {generate.isPending ? 'Generating…' : generate.isError ? 'Retry generation' : 'Generate PDF'}
            </Button>
          </div>
        </Panel>
        {!approved ? (
          <p className="flex flex-wrap items-center gap-2 rounded-xl bg-amber-50 px-5 py-3 text-sm text-amber-900">
            Blocked: status is <Status value={r.status} />.
            <TextLink to={r.submissionId ? `/approvals/${r.submissionId}` : `/optimization/${r.id}`}>{r.submissionId ? 'Open the submission' : 'Open the resume builder'}</TextLink>
          </p>
        ) : pdf ? (
          <Panel title={<>PDF record <Mock>Mock: no file produced</Mock></>}>
            <dl className="grid grid-cols-[9rem_1fr] gap-y-1 text-sm">
              <dt className="text-muted-foreground">PDF ID</dt><dd>{pdf.id}</dd>
              <dt className="text-muted-foreground">Version</dt><dd>{pdf.version}</dd>
              <dt className="text-muted-foreground">Checksum</dt><dd>{pdf.checksum}</dd>
              <dt className="text-muted-foreground">Generated</dt><dd>{when(pdf.generatedAt)}</dd>
            </dl>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => toast.info('Mock: there is no file to download yet')}>Download PDF (Mock)</Button>
              <Link to={`/resumes/${r.candidateId}`} className={buttonClass({ variant: 'outline' })}>Open repository record</Link>
              <Link to="/" className={buttonClass({ variant: 'outline' })}>Back to dashboard</Link>
            </div>
          </Panel>
        ) : (
          <p className="rounded-xl bg-green-50 px-5 py-3 text-sm font-medium text-green-800">Ready for generation • Approval version {approvalVersion} • PDF not yet created</p>
        )}
      </div>
    </>
  )
}
