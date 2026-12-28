import { useState, type ComponentProps, type DragEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Play, Upload, X } from 'lucide-react'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { StartButton } from '@/components/app/StartButton'
import { buttonClass, Choice, Confirm, Empty, GREEN, Mock, PageHeader, Panel, Query, Status, TextLink, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { extractJd, fileError, getJd, JD_UPLOAD_TYPES, listCustomers, listJds, readJdFile, saveJd, setJdStatus, type Extraction, type Jd, type JdInput, type JdStatus } from '@/services'

const STATUSES = ['Draft', 'Validated', 'Active', 'Closed']
const NewJd = () => <Link to="/jds/new" className={buttonClass()}>Create JD</Link>

const experience = (min: number | null, max: number | null) =>
  min === null && max === null ? 'Not mentioned' : max === null ? `${min}+ yrs` : min === null ? `Up to ${max} yrs` : `${min}–${max} yrs`

function copy(text: string) {
  navigator.clipboard.writeText(text).then(() => toast.success('Copied'), () => toast.error('Could not copy. Select the text and copy it yourself.'))
}

// "AWS / Azure" means either one, so both words are searched.
const keywords = (skills: string[]) => skills.flatMap((s) => s.split(' / ')).join(', ')
const either = (skill: string) => skill.split(' / ').map((s) => `"${s.replace(/"/g, '')}"`)
const allOf = (skills: string[]) => skills.map(either).map((p) => (p.length > 1 ? `(${p.join(' OR ')})` : p[0])).join(' AND ')
const anyOf = (skills: string[]) => skills.flatMap(either).join(' OR ')

type Requirements = Pick<JdInput, 'title' | 'mandatory' | 'preferred' | 'minExp' | 'maxExp' | 'roleDomain' | 'certifications' | 'qualification' | 'workMode'>

/** The result of a JD. Normal shows the skills as tags and copies them comma-separated; Boolean shows exactly what it copies. */
function SkillsPanel({ jd, warnings = [], actions, children }: { jd: Requirements; warnings?: string[]; actions?: ReactNode; children?: ReactNode }) {
  const [boolean, setBoolean] = useState(false)
  const facts = [
    ['Experience', experience(jd.minExp, jd.maxExp)], ['Role domain', jd.roleDomain], ['Work mode', jd.workMode],
    ['Certifications', jd.certifications.join(', ')], ['Qualification', jd.qualification],
  ].filter(([, value]) => value)
  const groups = [
    ['Must-have', jd.mandatory, allOf(jd.mandatory)],
    ['Good-to-have', jd.preferred, anyOf(jd.preferred)],
  ] as const
  return (
    <Panel title="Skills to search on Naukri"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {!children && (
            <div role="group" aria-label="Search format" className="flex gap-1 rounded-lg bg-muted p-1">
              {([['Normal', false], ['Boolean', true]] as const).map(([label, value]) => (
                <Button key={label} type="button" size="sm" variant={boolean === value ? 'default' : 'ghost'} aria-pressed={boolean === value} onClick={() => setBoolean(value)}>{label}</Button>
              ))}
            </div>
          )}
          {actions}
        </div>
      }>
      <div className="font-semibold">{jd.title || 'Role not found: click Correct these to add it'}</div>
      {warnings.length > 0 && (
        <ul role="status" className="rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900">
          {warnings.map((w) => <li key={w}>Check: {w}</li>)}
        </ul>
      )}
      {children ?? groups.map(([label, skills, query]) => (
        <div key={label} className="flex items-start gap-3 text-sm">
          <h3 className="w-24 shrink-0 pt-0.5 text-xs font-medium text-muted-foreground">{label}</h3>
          <div className="min-w-0 flex-1">
            {!skills.length ? <span className="text-muted-foreground">None found</span>
              : boolean ? <code className="text-xs break-words select-all">{query}</code>
                : <div className="flex flex-wrap gap-1">{skills.map((v) => <span key={v} className="rounded bg-[#eef4fd] px-1.5 py-0.5 text-xs">{v}</span>)}</div>}
          </div>
          <Button type="button" variant="outline" size="sm" aria-label={`Copy ${label} skills`} disabled={!skills.length}
            onClick={() => copy(boolean ? query : keywords(skills))}><Copy /> Copy</Button>
        </div>
      ))}
      <p className="text-xs text-muted-foreground">{facts.map(([label, value]) => `${label}: ${value}`).join(' · ')}</p>
    </Panel>
  )
}

export function JdList() {
  const [params, setParams] = useSearchParams()
  const [skip, setSkip] = useState(0)
  const [picked, setPicked] = useState('')
  const [asking, setAsking] = useState(false)
  const q = params.get('q') ?? ''
  const status = params.get('status') ?? ''
  const query = useQuery({ queryKey: ['jds', q, status, skip], queryFn: () => listJds({ q, status, skip }), placeholderData: keepPreviousData })
  const chosen = query.data?.items.find((j) => j.id === picked) // filtered or paged away counts as none
  const set = (key: string, value: string) => {
    setSkip(0)
    setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  }
  return (
    <>
      <PageHeader title="Job descriptions" sub="Customer requirements and their validation status." actions={<>
        <NewJd />
        {chosen && !chosen.sample ? <StartButton key={chosen.id} jd={chosen} />
          : <Button onClick={() => setAsking(true)}><Play /> Start</Button>}
      </>} />
      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{chosen?.sample ? 'This is a sample JD' : 'No JD selected'}</DialogTitle>
            <DialogDescription>{chosen?.sample ? 'Sample JDs are view-only. Select one of your own, or create a new one.' : 'Select a JD from the list, or create a new one.'}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setAsking(false)}>Close</Button>
            <NewJd />
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Input aria-label="Search job descriptions" placeholder="Search JD ID, customer or title" value={q} onChange={(e) => set('q', e.target.value)} className="w-72 bg-card" />
        <Choice label="Status" value={status} onChange={(v) => set('status', v)} all="Any status" options={STATUSES} />
      </div>
      <Query query={query} isEmpty={(d) => !d.total} empty={<Empty text="No job descriptions match."><NewJd /></Empty>}>
        {(d) => (
          <Card className="p-0">
            <Table>
              <TableHeader><TableRow>
                <TableHead>JD</TableHead><TableHead>Customer</TableHead><TableHead>Title</TableHead><TableHead>Experience</TableHead>
                <TableHead>Updated</TableHead><TableHead>Status</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.items.map((j) => (
                <TableRow key={j.id} data-state={j.id === picked ? 'selected' : undefined} className="cursor-pointer" onClick={() => setPicked(j.id)}>
                  <TableCell>
                    <input type="radio" name="jd" aria-label={`Select ${j.id}`} checked={j.id === picked} onChange={() => setPicked(j.id)} className="mr-2 align-middle accent-primary" />
                    <TextLink to={`/jds/${j.id}`}>{j.id}</TextLink>
                  </TableCell>
                  <TableCell>{j.customer}</TableCell>
                  <TableCell>{j.title}</TableCell>
                  <TableCell>{experience(j.minExp, j.maxExp)}</TableCell>
                  <TableCell>{when(j.updatedAt)}</TableCell>
                  <TableCell><Status value={j.status} /></TableCell>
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

export function JdDetail() {
  const { jdId = '' } = useParams()
  const qc = useQueryClient()
  const query = useQuery({ queryKey: ['jd', jdId], queryFn: () => getJd(jdId) })
  const change = useMutation({
    mutationFn: (s: JdStatus) => setJdStatus(jdId, s),
    onSuccess: (j) => { toast.success(`${j.id} is now ${j.status}`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Query query={query}>
      {(j) => (
        <>
          <PageHeader title={`${j.id} · ${j.title}`} sub={[j.customer, j.location, j.workMode, `by ${j.recruiter}`, `updated ${when(j.updatedAt)}`].filter(Boolean).join(' · ')}
            actions={j.sample ? <><Mock>Sample</Mock><Link to={`/matching/${j.id}`} className={buttonClass()}>View matches</Link></> : <>
              <Status value={j.status} />
              <Link to={`/jds/${j.id}/edit`} className={buttonClass({ variant: 'outline' })}>Edit</Link>
              {j.status === 'Draft' && <Button variant="outline" onClick={() => change.mutate('Validated')}>Mark validated</Button>}
              {j.status === 'Active'
                ? <Confirm trigger="Close JD" title={`Close ${j.id}?`} text="Matching stops for a closed JD until it is reopened." confirm="Close JD" onConfirm={() => change.mutate('Closed')} />
                : <Button variant="outline" onClick={() => change.mutate('Active')}>{j.status === 'Closed' ? 'Reopen' : 'Activate'}</Button>}
            </>} />
          <div className="grid gap-4 lg:grid-cols-2">
            <SkillsPanel jd={j} />
            <Panel title="Progress">
              <p className="text-sm">{j.evaluated} resumes evaluated • {j.shortlisted} shortlisted</p>
              <div className="flex flex-wrap gap-2">
                <Link to={`/resumes?jd=${j.id}`} className={buttonClass({ variant: 'outline' })}>Uploaded resumes</Link>
                <Link to={`/matching/${j.id}`} className={buttonClass({ variant: 'outline' })}>Ranking</Link>
              </div>
            </Panel>
            {j.jdText && <Panel title="Job description"><p className="max-h-96 overflow-auto text-sm whitespace-pre-wrap">{j.jdText}</p></Panel>}
          </div>
          {!j.sample && <div className="mt-4 flex flex-wrap justify-end gap-3"><StartButton jd={j} size="lg" /></div>}
        </>
      )}
    </Query>
  )
}

/** Create and edit share one form. */
export function JdEdit() {
  const { jdId } = useParams()
  const customers = useQuery({ queryKey: ['customers'], queryFn: listCustomers })
  const existing = useQuery({ queryKey: ['jd', jdId], queryFn: () => getJd(jdId!), enabled: !!jdId })
  return (
    <>
      <PageHeader title={jdId ? `Edit ${jdId}` : 'Create job description'} sub="Fill in the client and location, then paste or upload the JD." />
      <Query query={customers}>
        {(c) => (jdId
          ? <Query query={existing}>{(j) => (j.sample ? <Empty text="Sample job descriptions are read-only." /> : <JdForm key={j.id} customers={c} jd={j} />)}</Query>
          : <JdForm key="new" customers={c} />)}
      </Query>
    </>
  )
}

function Chips({ id, label, values, onChange }: { id: string; label: string; values: string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState('')
  const add = () => {
    const more = text.split(/[;,]/).map((s) => s.trim()).filter((s) => s && !values.includes(s))
    if (more.length) onChange([...values, ...more])
    setText('')
  }
  return (
    <div className="grid content-start gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} value={text} placeholder="Type and press Enter" onChange={(e) => setText(e.target.value)} onBlur={add}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } }} />
      <div className="flex flex-wrap gap-1.5">
        {values.map((v) => (
          <span key={v} className="flex items-center gap-1 rounded-md bg-[#eef4fd] px-2 py-1 text-xs">
            {v}
            <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}><X className="size-3" /></button>
          </span>
        ))}
      </div>
    </div>
  )
}

function JdForm({ customers, jd }: { customers: string[]; jd?: Jd }) {
  const go = useNavigate()
  const qc = useQueryClient()
  const [f, setF] = useState<JdInput>(jd ?? {
    customer: '', title: '', minExp: null, maxExp: null, location: '', workMode: '', mandatory: [], preferred: [], status: 'Draft', fileName: '',
    jdText: '', roleDomain: '', certifications: [], qualification: '',
  })
  const [found, setFound] = useState<Extraction>()
  const [editing, setEditing] = useState(false)
  const [edited, setEdited] = useState(!!jd) // hand-made or saved values that a new extraction would overwrite
  const set = (patch: Partial<JdInput>) => setF((p) => ({ ...p, ...patch }))
  const correct = (patch: Partial<JdInput>) => { set(patch); setEdited(true) }

  const extract = useMutation({
    mutationFn: extractJd,
    onSuccess: (r) => {
      setF((p) => ({
        ...p, title: r.title || p.title,
        location: !p.location || p.location === found?.location ? r.location : p.location,
        roleDomain: r.roleDomain, minExp: r.minExp, maxExp: r.maxExp, workMode: r.workMode,
        mandatory: r.mandatory, preferred: r.preferred, certifications: r.certifications, qualification: r.qualification,
      }))
      setFound(r)
      setEdited(false)
      setEditing(!r.title) // the role name is required, so ask for it when the JD has none
    },
    onError: (e) => toast.error(e.message),
  })
  const run = (text: string) => {
    if (!edited || window.confirm('Replace your current role, skills and experience with what is read from this JD?')) extract.mutate(text)
  }
  const upload = useMutation({
    mutationFn: readJdFile,
    onSuccess: (r) => { set({ jdText: r.text, fileName: r.fileName }); run(r.text) },
    onError: (e) => toast.error(e.message),
  })
  const save = useMutation({
    mutationFn: () => saveJd({ ...f, status: jd ? jd.status : f.mandatory.length ? 'Active' : 'Draft' }, jd?.id),
    onSuccess: (j) => {
      toast.success(`${j.id} saved`)
      qc.invalidateQueries()
      go(`/jds/${j.id}`)
    },
    onError: (e) => toast.error(e.message),
  })

  const take = (file?: File) => {
    if (!file) return
    const bad = JD_UPLOAD_TYPES.includes(file.name.split('.').pop()!.toLowerCase()) ? fileError(file) : `${file.name}: only PDF, DOCX or TXT files`
    if (bad) toast.error(bad)
    else upload.mutate(file)
  }
  const busy = extract.isPending || upload.isPending
  const showResult = !!found || !!jd || editing
  const problem =
    !f.customer.trim() ? 'Enter the client name'
      : !f.title.trim() ? (showResult ? 'Add the role name' : 'Paste or upload the JD and click Get skills')
        : f.minExp !== null && f.maxExp !== null && f.minExp > f.maxExp ? 'Minimum experience cannot exceed maximum'
          : ''
  const field = (key: 'title' | 'customer' | 'location' | 'roleDomain' | 'qualification', label: string, props: ComponentProps<typeof Input>) => (
    <div className="grid content-start gap-1.5">
      <Label htmlFor={key}>{label}</Label>
      <Input id={key} maxLength={150} value={f[key]} onChange={(e) => set({ [key]: e.target.value })} {...props} />
    </div>
  )

  return (
    <Card className="p-5">
      <form onSubmit={(e) => e.preventDefault()} className="grid gap-4">
        <div className="grid gap-4 md:grid-cols-2">
          {field('customer', 'Client name *', { list: 'customers' })}
          {field('location', 'Location', { list: 'locations' })}
          <datalist id="customers">{customers.map((c) => <option key={c} value={c} />)}</datalist>
          <datalist id="locations">{['Hyderabad', 'Bengaluru', 'Pune', 'Remote'].map((c) => <option key={c} value={c} />)}</datalist>
        </div>
        <div className="grid gap-2 rounded-xl border border-dashed border-primary/40 bg-[#eef4fd] p-4"
          onDragOver={(e: DragEvent) => e.preventDefault()} onDrop={(e: DragEvent) => { e.preventDefault(); take(e.dataTransfer.files[0]) }}>
          <Label htmlFor="jdText">Job description: paste it here, or drop a PDF / DOCX / TXT file</Label>
          <Textarea id="jdText" rows={8} className="max-h-80 bg-card" value={f.jdText} onChange={(e) => set({ jdText: e.target.value, fileName: '' })} />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" disabled={!f.jdText.trim() || busy} onClick={() => run(f.jdText)}>Get skills</Button>
            <label className={`${buttonClass({ variant: 'outline' })} cursor-pointer has-focus-visible:ring-3`}>
              <Upload /> Upload file
              <input type="file" className="sr-only" disabled={busy} accept={JD_UPLOAD_TYPES.map((t) => `.${t}`).join(',')} onChange={(e) => { take(e.target.files?.[0]); e.target.value = '' }} />
            </label>
            {busy && <span role="status" className="text-sm">{upload.isPending ? 'Reading the file…' : 'Finding skills…'}</span>}
            {f.fileName && <span className="text-sm">{f.fileName}</span>}
          </div>
        </div>
        {showResult ? (
          <SkillsPanel jd={f} warnings={found?.warnings}
            actions={<Button type="button" variant="outline" size="sm" onClick={() => setEditing(!editing)}>{editing ? 'Done' : 'Correct these'}</Button>}>
            {editing ? (
              <div className="grid gap-4 md:grid-cols-2">
                <div className="md:col-span-2">{field('title', 'Role name *', { onChange: (e) => correct({ title: e.target.value }) })}</div>
                <Chips id="mandatory" label="Must-have" values={f.mandatory} onChange={(mandatory) => correct({ mandatory })} />
                <Chips id="preferred" label="Good-to-have" values={f.preferred} onChange={(preferred) => correct({ preferred })} />
                {(['minExp', 'maxExp'] as const).map((k) => (
                  <div key={k} className="grid content-start gap-1.5">
                    <Label htmlFor={k}>{k === 'minExp' ? 'Min experience (years)' : 'Max experience (years)'}</Label>
                    <Input id={k} type="number" min={0} max={60} step={0.5} value={f[k] ?? ''}
                      onChange={(e) => correct({ [k]: e.target.value === '' ? null : e.target.valueAsNumber })} />
                  </div>
                ))}
                {field('roleDomain', 'Role domain', { maxLength: 80, onChange: (e) => correct({ roleDomain: e.target.value }) })}
                <Choice label="Work mode" value={f.workMode} onChange={(workMode) => correct({ workMode })} all="Not specified" options={['Onsite', 'Hybrid', 'Remote']} />
                <Chips id="certifications" label="Certifications" values={f.certifications} onChange={(certifications) => correct({ certifications })} />
                {field('qualification', 'Qualification', { maxLength: 500, onChange: (e) => correct({ qualification: e.target.value }) })}
              </div>
            ) : undefined}
          </SkillsPanel>
        ) : (
          <button type="button" className="justify-self-start text-sm text-primary underline" onClick={() => setEditing(true)}>Type the skills yourself instead</button>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {problem && <span className="mr-auto text-sm text-muted-foreground">{problem}.</span>}
          <Link to={jd ? `/jds/${jd.id}` : '/jds'} className={buttonClass({ variant: 'ghost' })}>Cancel</Link>
          <Button type="button" className={GREEN} disabled={!!problem || busy || save.isPending} onClick={() => save.mutate()}>Save JD</Button>
        </div>
      </form>
    </Card>
  )
}
