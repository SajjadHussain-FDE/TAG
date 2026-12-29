import { useState, type ComponentProps, type DragEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Play, Upload, X } from 'lucide-react'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { StartButton } from '@/components/app/StartButton'
import { buttonClass, Choice, Confirm, Empty, GREEN, Mock, PageHeader, Panel, Query, Status, TextLink, useRole, when } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { clearJds, extractJd, fileError, getJd, JD_UPLOAD_TYPES, listCustomers, listJdMembers, listJds, readJdFile, saveJd, setJdOwner, setJdStatus, type Extraction, type Jd, type JdInput, type JdStatus } from '@/services'
import { ApiError } from '@/lib/api'

const STATUSES = [{ value: 'open', label: 'Open' }, { value: 'Closed', label: 'Closed' }]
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

/** One labelled line of the key skills page. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-b py-3 text-sm last:border-0 sm:grid-cols-[9rem_1fr] sm:gap-3">
      <h3 className="text-xs font-medium text-muted-foreground sm:pt-0.5">{label}</h3>
      <div className="min-w-0">{children}</div>
    </div>
  )
}

const AiNote = () => <span className="text-xs text-muted-foreground"> (AI-written)</span>

/** What was read from a JD. Normal shows the skills as tags and copies them comma-separated; Boolean shows exactly what it copies. */
function SkillsPanel({ jd, warnings = [], actions }: { jd: Jd; warnings?: string[]; actions?: ReactNode }) {
  const [boolean, setBoolean] = useState(false)
  const groups = [
    ['Must-have', jd.mandatory, allOf(jd.mandatory)],
    ['Good-to-have', jd.preferred, anyOf(jd.preferred)],
  ] as const
  const facts = [
    ['Location', jd.location], ['Work mode', jd.workMode], ['Certifications', jd.certifications.join(', ')], ['Qualification', jd.qualification],
  ].filter(([, value]) => value)
  return (
    <Panel title="Key skills"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Search format" className="flex gap-1 rounded-lg bg-muted p-1">
            {([['Normal', false], ['Boolean', true]] as const).map(([label, value]) => (
              <Button key={label} type="button" size="sm" variant={boolean === value ? 'default' : 'ghost'} aria-pressed={boolean === value} onClick={() => setBoolean(value)}>{label}</Button>
            ))}
          </div>
          {actions}
        </div>
      }>
      {warnings.length > 0 && (
        <ul role="status" className="rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900">
          {warnings.map((w) => <li key={w}>Check: {w}</li>)}
        </ul>
      )}
      <div>
        <Row label="Title / Role"><span className="text-base font-semibold">{jd.title}</span></Row>
        <Row label="Role summary">
          {jd.summary ? <p>{jd.summary}<AiNote /></p>
            : <span className="text-muted-foreground">{jd.sample ? 'Not available' : 'Not available: click Edit JD, then Next to generate it'}</span>}
        </Row>
        <Row label="Domain">
          <div className="font-medium">{jd.roleDomain || 'Not mentioned'}</div>
          {jd.domainNote && <p className="text-muted-foreground">{jd.domainNote}<AiNote /></p>}
        </Row>
        <Row label="Years of experience">{experience(jd.minExp, jd.maxExp)}</Row>
        {groups.map(([label, skills, query]) => (
          <Row key={label} label={`${label} skills`}>
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                {!skills.length ? <span className="text-muted-foreground">None found</span>
                  : boolean ? <code className="text-xs break-words select-all">{query}</code>
                    : <div className="flex flex-wrap gap-1">{skills.map((v) => <span key={v} className="rounded bg-[#eef4fd] px-1.5 py-0.5 text-xs">{v}</span>)}</div>}
              </div>
              <Button type="button" variant="outline" size="sm" aria-label={`Copy ${label} skills`} disabled={!skills.length}
                onClick={() => copy(boolean ? query : keywords(skills))}><Copy /> Copy</Button>
            </div>
          </Row>
        ))}
        {facts.map(([label, value]) => <Row key={label} label={label}>{value}</Row>)}
      </div>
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
  const qc = useQueryClient()
  const { canClear } = useRole()
  const clear = useMutation({
    mutationFn: clearJds,
    onSuccess: ({ deleted }) => {
      toast.success(`${deleted} job description(s) deleted`)
      setPicked('')
      setSkip(0)
      qc.removeQueries({ queryKey: ['jd'] })
      qc.invalidateQueries()
    },
    onError: (e) => toast.error(e.message),
  })
  const set = (key: string, value: string) => {
    setSkip(0)
    setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  }
  return (
    <>
      <PageHeader title="Job descriptions" sub="Customer requirements and their validation status." actions={<>
        {canClear && <Confirm trigger="Clear all" title="Delete all your job descriptions?" confirm="Delete all"
          text="This deletes every job description you own, including any hidden by your search or filter. Teammates' are not touched. Resumes are kept, without a JD or ranking. This cannot be undone."
          disabled={clear.isPending} onConfirm={() => clear.mutate()} />}
        <NewJd />
        {chosen && !chosen.sample ? <StartButton key={chosen.id} jd={chosen} resume />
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
                <TableHead>Last worked</TableHead><TableHead>Updated</TableHead><TableHead>Status</TableHead>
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
                  <TableCell>{j.lastWorked ? <>{j.lastWorked.name}<div className="text-xs text-muted-foreground">{when(j.lastWorked.at)}</div></> : '—'}</TableCell>
                  <TableCell>{when(j.updatedAt)}</TableCell>
                  <TableCell><Status value={j.stage ?? j.status} /></TableCell>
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

function Ownership({ jd }: { jd: Jd }) {
  const qc = useQueryClient()
  const { isManager } = useRole()
  const members = useQuery({ queryKey: ['jd-members'], queryFn: listJdMembers, enabled: isManager })
  const assign = useMutation({
    mutationFn: (ownerId: string) => setJdOwner(jd.id, ownerId),
    onSuccess: (j) => { toast.success(`${j.id} now belongs to ${j.recruiter}`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  const options = (members.data ?? []).map((m) => ({ value: m.id, label: m.name }))
  const listed = options.some((o) => o.value === jd.ownerId) // not so for a disabled member or an older job
  return (
    <div className="mb-4 flex flex-wrap items-end gap-4">
      {isManager && <Choice label="Assigned to" value={listed ? jd.ownerId! : ''} all={listed ? undefined : jd.ownerId ? jd.recruiter : 'Unassigned'}
        options={options} onChange={(v) => v && assign.mutate(v)} />}
      <p className="pb-1.5 text-sm text-muted-foreground">
        {!isManager && <>Owner: <span className="font-medium text-foreground">{jd.recruiter}</span> · </>}
        {jd.lastWorked && <>Last worked: <span className="font-medium text-foreground">{jd.lastWorked.name}</span>, {when(jd.lastWorked.at)}</>}
        {!!jd.workedBy?.length && <> · Worked on by: {jd.workedBy.join(', ')}</>}
      </p>
    </div>
  )
}

export function JdDetail() {
  const { jdId = '' } = useParams()
  const qc = useQueryClient()
  const query = useQuery({ queryKey: ['jd', jdId], queryFn: () => getJd(jdId) })
  const go = useNavigate()
  const { pathname, state } = useLocation() // step 1 hands over what needs checking
  const [editing, setEditing] = useState(!!state?.edit)
  const done = () => { setEditing(false); go(pathname, { replace: true }) } // old warnings no longer apply
  const change = useMutation({
    mutationFn: (s: JdStatus) => setJdStatus(jdId, s),
    onSuccess: (j) => { toast.success(`${j.id} ${j.status === 'Closed' ? 'closed' : 'reopened'}`); qc.invalidateQueries() },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Query query={query}>
      {(j) => (
        <>
          <PageHeader title={`${j.id} · ${j.title}`} sub={[j.customer, j.location, j.workMode, `updated ${when(j.updatedAt)}`].filter(Boolean).join(' · ')}
            actions={j.sample ? <><Mock>Sample</Mock><Link to={`/matching/${j.id}`} className={buttonClass()}>View matches</Link></> : <>
              <Status value={j.stage ?? j.status} />
              <Link to={`/jds/${j.id}/edit`} className={buttonClass({ variant: 'outline' })}>Edit JD</Link>
              {j.status === 'Closed'
                ? <Button variant="outline" onClick={() => change.mutate(j.mandatory.length ? 'Active' : 'Draft')}>Reopen</Button>
                : <Confirm trigger="Close JD" title={`Close ${j.id}?`} text="Matching stops for a closed JD until it is reopened." confirm="Close JD" onConfirm={() => change.mutate('Closed')} />}
            </>} />
          {!j.sample && <Ownership jd={j} />}
          <div className="grid gap-4">
            {editing && !j.sample ? <SkillsEditor key={j.id} jd={j} onDone={done} onCancel={() => setEditing(false)} />
              : <SkillsPanel jd={j} warnings={state?.warnings}
                actions={!j.sample && <Button type="button" variant="outline" size="sm" onClick={() => setEditing(true)}>Correct these</Button>} />}
            {j.jdText && <Panel title="Job description"><p className="max-h-96 overflow-auto text-sm whitespace-pre-wrap">{j.jdText}</p></Panel>}
          </div>
          {!j.sample && !editing && <div className="mt-4 flex flex-wrap justify-end gap-3"><StartButton jd={j} size="lg" label="Next" /></div>}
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
      <PageHeader title={jdId ? `Edit ${jdId}` : 'Create job description'} sub="Add the client name and the JD, then click Next." />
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

function SkillsEditor({ jd, onDone, onCancel }: { jd: Jd; onDone: () => void; onCancel: () => void }) {
  const qc = useQueryClient()
  const [f, setF] = useState<JdInput>(jd)
  const set = (patch: Partial<JdInput>) => setF((p) => ({ ...p, ...patch }))
  const save = useMutation({
    mutationFn: () => saveJd(f, jd.id),
    onSuccess: (j) => { toast.success(`${j.id} saved`); qc.setQueryData(['jd', j.id], j); qc.invalidateQueries(); onDone() },
    onError: (e) => toast.error(e.message),
  })
  const problem = !f.title.trim() ? 'Add the role name'
    : f.minExp !== null && f.maxExp !== null && f.minExp > f.maxExp ? 'Minimum experience cannot exceed maximum'
      : ''
  const field = (key: 'title' | 'location' | 'roleDomain' | 'qualification', label: string, props?: ComponentProps<typeof Input>) => (
    <div className="grid content-start gap-1.5">
      <Label htmlFor={key}>{label}</Label>
      <Input id={key} maxLength={150} value={f[key]} onChange={(e) => set({ [key]: e.target.value })} {...props} />
    </div>
  )
  return (
    <Panel title="Correct the key skills">
      <form onSubmit={(e) => e.preventDefault()} className="grid gap-4 md:grid-cols-2">
        <div className="md:col-span-2">{field('title', 'Title / Role *')}</div>
        <div className="grid gap-1.5 md:col-span-2">
          <Label htmlFor="summary">Role summary</Label>
          <Textarea id="summary" rows={3} maxLength={600} value={f.summary ?? ''} onChange={(e) => set({ summary: e.target.value })} />
        </div>
        {/* the explanation belongs to the old domain, so it goes with it */}
        <div className="md:col-span-2">{field('roleDomain', 'Domain', { maxLength: 80, onChange: (e) => set({ roleDomain: e.target.value, domainNote: '' }) })}</div>
        {(['minExp', 'maxExp'] as const).map((k) => (
          <div key={k} className="grid content-start gap-1.5">
            <Label htmlFor={k}>{k === 'minExp' ? 'Min experience (years)' : 'Max experience (years)'}</Label>
            <Input id={k} type="number" min={0} max={60} step={0.5} value={f[k] ?? ''}
              onChange={(e) => set({ [k]: e.target.value === '' ? null : e.target.valueAsNumber })} />
          </div>
        ))}
        <Chips id="mandatory" label="Must-have" values={f.mandatory} onChange={(mandatory) => set({ mandatory })} />
        <Chips id="preferred" label="Good-to-have" values={f.preferred} onChange={(preferred) => set({ preferred })} />
        {field('location', 'Location', { list: 'locations' })}
        <datalist id="locations">{['Hyderabad', 'Bengaluru', 'Pune', 'Remote'].map((c) => <option key={c} value={c} />)}</datalist>
        <Choice label="Work mode" value={f.workMode} onChange={(workMode) => set({ workMode })} all="Not specified" options={['Onsite', 'Hybrid', 'Remote']} />
        <Chips id="certifications" label="Certifications" values={f.certifications} onChange={(certifications) => set({ certifications })} />
        {field('qualification', 'Qualification', { maxLength: 500 })}
        <div className="flex flex-wrap items-center justify-end gap-2 md:col-span-2">
          {problem && <span className="mr-auto text-sm text-muted-foreground">{problem}.</span>}
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button type="button" className={GREEN} disabled={!!problem || save.isPending} onClick={() => save.mutate()}>Save</Button>
        </div>
      </form>
    </Panel>
  )
}

const BLANK: JdInput = {
  customer: '', title: '', minExp: null, maxExp: null, location: '', workMode: '', mandatory: [], preferred: [], status: 'Draft', fileName: '',
  jdText: '', roleDomain: '', summary: '', domainNote: '', certifications: [], qualification: '',
}

/** Step 1 takes only the client and the JD. Next reads it, saves it and opens the key skills. */
function JdForm({ customers, jd }: { customers: string[]; jd?: Jd }) {
  const go = useNavigate()
  const qc = useQueryClient()
  const [customer, setCustomer] = useState(jd?.customer ?? '')
  const [jdText, setJdText] = useState(jd?.jdText ?? '')
  const [fileName, setFileName] = useState(jd?.fileName ?? '')
  const [role, setRole] = useState('')
  // set when a first Next could not finish: the AI failed or found no role name
  const [tried, setTried] = useState<{ text: string; result?: Extraction }>()
  const retrying = tried?.text === jdText
  const failed = retrying && !tried.result
  const askRole = retrying && !jd?.title

  const upload = useMutation({
    mutationFn: readJdFile,
    onSuccess: (r) => { setJdText(r.text); setFileName(r.fileName) },
    onError: (e) => toast.error(e.message),
  })
  const next = useMutation({
    mutationFn: async (manual: boolean) => { // manual: carry on without the AI
      let result = retrying ? tried.result : undefined
      // an unchanged JD is not read again, so corrections made on the key skills page stay
      if (!manual && !result && (!jd || jd.jdText !== jdText || !jd.summary)
        && (!jd || window.confirm('Replace the role, skills and experience with what is read from this JD? Cancel keeps the current ones.'))) {
        try {
          result = await extractJd(jdText)
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 422)) setTried({ text: jdText }) // 422: the text itself is the problem
          throw e
        }
      }
      const title = result?.title || jd?.title || role.trim()
      if (!title) {
        setTried({ text: jdText, result })
        return null
      }
      const { suggested: _s, warnings, evidence: _e, ...read } = result ?? ({} as Partial<Extraction>)
      const input: JdInput = { ...(jd ?? BLANK), ...read, title, customer, jdText, fileName, location: read.location || jd?.location || '' }
      if (input.status === 'Active' && !input.mandatory.length) input.status = 'Draft'
      const saved = await saveJd(input, jd?.id)
      return { saved, warnings, edit: manual }
    },
    onSuccess: (r) => {
      if (!r) return
      qc.setQueryData(['jd', r.saved.id], r.saved) // or the editor could open on the old copy
      qc.invalidateQueries()
      go(`/jds/${r.saved.id}`, { state: { warnings: r.warnings, edit: r.edit } })
    },
    onError: (e) => toast.error(e.message),
  })

  const take = (file?: File) => {
    if (!file) return
    const bad = JD_UPLOAD_TYPES.includes(file.name.split('.').pop()!.toLowerCase()) ? fileError(file) : `${file.name}: only PDF, DOCX or TXT files`
    if (bad) toast.error(bad)
    else upload.mutate(file)
  }
  const busy = next.isPending || upload.isPending
  const problem = !customer.trim() ? 'Enter the client name'
    : !jdText.trim() ? 'Paste or upload the JD'
      : askRole && !failed && !role.trim() ? 'The role name could not be read: type it'
        : ''

  return (
    <Card className="p-5">
      <form onSubmit={(e) => e.preventDefault()} className="grid gap-4">
        <div className="grid gap-1.5 md:max-w-md">
          <Label htmlFor="customer">Client name *</Label>
          <Input id="customer" maxLength={150} list="customers" value={customer} onChange={(e) => setCustomer(e.target.value)} />
          <datalist id="customers">{customers.map((c) => <option key={c} value={c} />)}</datalist>
        </div>
        <div className="grid gap-2 rounded-xl border border-dashed border-primary/40 bg-[#eef4fd] p-4"
          onDragOver={(e: DragEvent) => e.preventDefault()} onDrop={(e: DragEvent) => { e.preventDefault(); take(e.dataTransfer.files[0]) }}>
          <Label htmlFor="jdText">Job description *: paste it here, or drop a PDF / DOCX / TXT file</Label>
          <Textarea id="jdText" rows={12} className="max-h-96 bg-card" value={jdText} onChange={(e) => { setJdText(e.target.value); setFileName('') }} />
          <div className="flex flex-wrap items-center gap-2">
            <label className={`${buttonClass({ variant: 'outline' })} cursor-pointer has-focus-visible:ring-3`}>
              <Upload /> Upload file
              <input type="file" className="sr-only" disabled={busy} accept={JD_UPLOAD_TYPES.map((t) => `.${t}`).join(',')} onChange={(e) => { take(e.target.files?.[0]); e.target.value = '' }} />
            </label>
            {busy && <span role="status" className="text-sm">{upload.isPending ? 'Reading the file…' : 'Reading the JD…'}</span>}
            {fileName && <span className="text-sm">{fileName}</span>}
          </div>
        </div>
        {askRole && (
          <div className="grid gap-1.5 md:max-w-md">
            <Label htmlFor="role">Role name *</Label>
            <Input id="role" maxLength={150} value={role} onChange={(e) => setRole(e.target.value)} />
          </div>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {problem && <span className="mr-auto text-sm text-muted-foreground">{problem}.</span>}
          <Link to={jd ? `/jds/${jd.id}` : '/jds'} className={buttonClass({ variant: 'ghost' })}>Cancel</Link>
          {failed && <Button type="button" variant="outline" disabled={!customer.trim() || !(jd?.title || role.trim()) || busy} onClick={() => next.mutate(true)}>Enter skills myself</Button>}
          <Button type="button" className={GREEN} disabled={!!problem || busy} onClick={() => next.mutate(false)}>Next</Button>
        </div>
      </form>
    </Card>
  )
}
