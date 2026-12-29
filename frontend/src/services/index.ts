/**
 * The only door to product data. Pages call these. Job descriptions, resumes and matching are real (API); the rest still reads the mock store.
 * See docs/BACKEND_TODO.md. `by` is the signed-in person's name: a real server takes it from the session instead.
 */
import { api, ApiError, PAGE_SIZE, type Page } from '@/lib/api'
import { CANDIDATES, CUSTOMERS, JDS } from './mock/data'
import { read, write, type Db } from './mock/store'
import type {
  Candidate, TrackerField, CandidateSource, Dashboard, DashboardQuery, Decision, DocumentView, Jd, JdInput, JdStatus, Match,
  PdfOptions, RankedMatch, RankingState, Resolution, Resume, ResumeText, ResumeView, SubmissionView, UploadResult,
} from './types'

export type * from './types'

export const TEMPLATES = ['Corporate v1.2', 'Corporate v1.1']
export const UPLOAD_TYPES = ['pdf', 'doc', 'docx', 'txt', 'zip', 'csv', 'xlsx']
export const JD_UPLOAD_TYPES = ['pdf', 'docx', 'txt']
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024

const now = () => new Date().toISOString()
const checksum = () => `mock-${Math.random().toString(16).slice(2, 8)}`

function need<T>(x: T | undefined, what: string): T {
  if (x === undefined) throw new Error(`${what} not found`)
  return x
}
const page = <T>(all: T[], skip = 0): Page<T> => ({ items: all.slice(skip, skip + PAGE_SIZE), total: all.length, limit: PAGE_SIZE, skip })

export function fileError(f: { name: string; size: number }): string {
  if (!UPLOAD_TYPES.includes(f.name.split('.').pop()!.toLowerCase())) return `${f.name}: only ${UPLOAD_TYPES.join(', ').toUpperCase()} files`
  const limit = f.name.toLowerCase().endsWith('.zip') ? 5 * MAX_UPLOAD_BYTES : MAX_UPLOAD_BYTES
  if (f.size > limit) return `${f.name}: larger than ${limit / 1024 / 1024} MB`
  return ''
}

// ---------- dashboard ----------
export async function getDashboard(q: DashboardQuery = {}) {
  const { items } = await api.jds({ limit: 100 }) // shortcut: recent activity covers the newest 100 JDs; aggregate on the server when that is too few
  await remember(items)
  return read((): Dashboard => {
    const since = q.days ? Date.now() - q.days * 86_400_000 : 0
    const real = items // not the cache: it may still hold JDs someone else has cleared
    const activity = real
      .filter((j) => (!q.customer || j.customer === q.customer) &&
        (!q.status || j.stage === q.status) && Date.parse(j.updatedAt) >= since)
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
      .map((j) => ({ jdId: j.id, title: j.title, evaluated: j.evaluated, shortlisted: j.shortlisted, updatedAt: j.updatedAt, status: j.stage ?? j.status }))
    return {
      kpis: { activeJds: 24, resumesProcessed: 1284, above85: 146, pendingApprovals: 18 }, // wireframe totals, not the seeded rows
      distribution: [{ band: '>85%', count: 146 }, { band: '70–85%', count: 312 }, { band: '50–69%', count: 405 }, { band: '<50%', count: 421 }],
      queue: [
        { label: 'Review 6 new JDs', to: '/jds?status=open' },
        { label: 'Verify 12 profiles', to: '/resumes' },
        { label: 'Submit 4 resumes', to: '/optimization' },
        { label: 'Resolve 3 alerts', to: '/matching/JD-1042/RES-10001/validation' },
      ],
      activity,
      customers: [...new Set([...CUSTOMERS, ...real.map((j) => j.customer)])],
    }
  })
}

// ---------- job descriptions ----------
/** Server JDs are copied into the mock store, so the screens that are still mock can look them up. */
const remember = (jds: Jd[]) =>
  write((d) => jds.map((j) => {
    const copy = j
    const i = d.jds.findIndex((x) => x.id === j.id)
    const cached = { ...copy, jdText: '' } // nothing mock needs the text, and sessionStorage is small
    if (i < 0) d.jds.push(cached)
    else d.jds[i] = cached
    return copy
  }))
const one = async (jd: Promise<Jd>) => (await remember([await jd]))[0]

export const listCustomers = () => read(() => CUSTOMERS)

export async function listJds(o: { q?: string; status?: string; skip?: number } = {}) {
  const found = await api.jds({ ...o, limit: PAGE_SIZE })
  return { ...found, items: await remember(found.items) }
}

export const getJd = (id: string) =>
  JDS.some((j) => j.id === id) ? read((d) => need(d.jds.find((j) => j.id === id), id)) : one(api.jd(id))

export const extractJd = (text: string) => api.extractJd(text)
export const readJdFile = (file: File) => api.readJdFile(file)

export const saveJd = (input: JdInput, id?: string) => one(id ? api.updateJd(id, input) : api.createJd(input))

export const setJdStatus = (id: string, status: JdStatus) => one(api.setJdStatus(id, status))
export const listJdMembers = async () => (await api.jdMembers()).items
export const getTeamBoard = () => api.teamBoard()
export const setJdOwner = (id: string, ownerId: string) => one(api.setJdOwner(id, ownerId))
export async function clearJds() {
  const done = await api.clearJds()
  await write((d) => {
    d.matches = d.matches.filter((m) => isSampleJd(m.jdId))
    d.jds = d.jds.filter((j) => j.sample)
  })
  return done
}

// ---------- candidates ----------
/** Uploaded resumes are copied into the mock store, like JDs, for the screens that are still mock. */
const keep = (all: Candidate[]) =>
  write((d) => all.map((c) => {
    const i = d.candidates.findIndex((x) => x.id === c.id)
    const cached = { ...c, profile: undefined }
    if (i < 0) d.candidates.push(cached)
    else d.candidates[i] = cached
    return c
  }))
const keepOne = async (c: Promise<Candidate>) => (await keep([await c]))[0]
const isSample = (id: string) => CANDIDATES.some((c) => c.id === id)

/** Jobs a resume can be uploaded to. */
export const listOpenJobs = async () => (await api.jds({ limit: 100 })).items.filter((j) => j.status !== 'Closed')

export async function listCandidates(o: { jd?: string; status?: string; skip?: number; limit?: number } = {}) {
  const found = await api.resumes({ limit: PAGE_SIZE, ...o })
  await keep(found.items)
  return found
}

export async function getCandidate(id: string) {
  const fresh = isSample(id) ? undefined : await keepOne(api.resume(id))
  const jd = fresh?.jdDeleted ? undefined : fresh?.jdId // nothing to rank against any more
  if (jd) {
    // the result lives on the server; without this the profile says "not ranked" until the Matching screen is opened
    await getJd(jd)
    const found = await api.match(jd, id).then((m) => [{ ...m, text: undefined }], (e) => {
      if (e instanceof ApiError && e.status === 404) return []
      throw e
    })
    await keepMatches(found, (m) => m.jdId === jd && m.candidateId === id)
  }
  return read((d) => ({
    candidate: fresh ?? need(d.candidates.find((c) => c.id === id), id),
    matches: d.matches.filter((m) => m.candidateId === id && !(fresh?.jdDeleted && m.jdId === fresh.jdId)).map((m) => ({ ...m, jd: need(d.jds.find((j) => j.id === m.jdId), m.jdId) })),
  }))
}

/** One request per chosen file, so one bad file does not lose the rest. A ZIP or spreadsheet yields many resumes. */
export async function uploadResumes(files: File[], jdId: string, source: CandidateSource): Promise<UploadResult> {
  const out: UploadResult = { items: [], skipped: [] }
  for (const file of files) {
    try {
      const r = await api.uploadResume(jdId, source, file)
      out.items.push(...r.items)
      out.skipped.push(...r.skipped)
    } catch (e) {
      out.skipped.push({ name: file.name, reason: (e as Error).message })
    }
  }
  await keep(out.items)
  return out
}

export const retryParsing = (id: string) => keepOne(api.retryResume(id))
export const updateCandidate = (id: string, fields: Pick<Candidate, 'name' | 'email' | 'phone'>) =>
  isSample(id)
    ? write((d) => Object.assign(need(d.candidates.find((c) => c.id === id), id), fields))
    : keepOne(api.correctResume(id, fields))
export const resumeFile = (id: string) => api.resumeFile(id)

// ---------- matching ----------
const ranked = (d: Db, m: Match): RankedMatch => ({ ...m, candidate: need(d.candidates.find((c) => c.id === m.candidateId), m.candidateId) })
export const isSampleJd = (id: string) => JDS.some((j) => j.id === id)
export const selectCandidates = (jdId: string, ids: string[], selected: boolean) => api.selectMatches(jdId, ids, selected)
export const listTracker = (jdId: string) => api.tracker(jdId)
export const saveTracker = (jdId: string, id: string, cells: Partial<Record<TrackerField, string>>) => api.saveTracker(jdId, id, cells)
export const listFormatted = (jdId: string) => api.formatted(jdId)
export const runFormatting = (jdId: string, o?: { again?: boolean; auto?: boolean }) => api.runFormat(jdId, o)
export const profileZip = (jdId: string) => api.profileZip(jdId)
export const getProfile = (jdId: string, id: string) => api.profile(jdId, id)
export const undoFormatting = (jdId: string, id: string, undo: number[]) => api.undoFormat(jdId, id, undo)
export const profileFile = (jdId: string, id: string) => api.profileFile(jdId, id)

const NOTHING_RUNNING: RankingState = { pending: 0, failed: [], unranked: 0, stale: 0 }

/** Real results are copied into the mock store, for the screens that are still mock (validation, optimization, approvals). */
const keepMatches = (rows: RankedMatch[], replaces: (m: Match) => boolean) =>
  write((d) => {
    d.matches = [...d.matches.filter((m) => !replaces(m)), ...rows.map((r): Match => ({ ...r, candidate: undefined }) as Match)]
    for (const { candidate } of rows) {
      const i = d.candidates.findIndex((c) => c.id === candidate.id)
      if (i < 0) d.candidates.push(candidate)
      else d.candidates[i] = candidate
    }
  })

export const listMatches = async (jdId: string) => {
  const jd = await getJd(jdId)
  let all: RankedMatch[], state = NOTHING_RUNNING
  if (isSampleJd(jdId)) {
    all = await read((d) => d.matches.filter((m) => m.jdId === jdId && d.candidates.some((c) => c.id === m.candidateId)).map((m) => ranked(d, m)))
  } else {
    const { items, ...rest } = await api.matches(jdId)
    await keepMatches(items, (m) => m.jdId === jdId)
    all = items
    state = rest
  }
  return { jd, items: all, scored: all.length, locations: [...new Set(all.map((m) => m.candidate.location).filter(Boolean))], ...state }
}

/** The jobs that can be ranked. `current` is always included, whatever its status. */
export const listScoredJds = async (current: string) => {
  const { items } = await api.jds({ limit: 100 })
  await remember(items)
  const own = new Set(items.map((j) => j.id)) // the cache may also hold a teammate's job a Manager opened
  if (current) await getJd(current).catch((e) => { if (!(e instanceof ApiError && e.status === 404)) throw e })
  return read((d) => d.jds.filter((j) => j.id === current || ((own.has(j.id) || j.sample) && (j.status === 'Active' || d.matches.some((m) => m.jdId === j.id)))))
}

export const getMatch = async (jdId: string, candidateId: string) => {
  await getJd(jdId)
  let text = ''
  if (!isSampleJd(jdId)) {
    const { text: resumeText, ...m } = await api.match(jdId, candidateId)
    await keepMatches([m], (x) => x.jdId === jdId && x.candidateId === candidateId)
    text = resumeText
  }
  return read((d) => {
    const m = need(d.matches.find((x) => x.jdId === jdId && x.candidateId === candidateId), 'Match')
    return {
      ...ranked(d, m),
      text,
      jd: need(d.jds.find((j) => j.id === jdId), jdId),
      openIssues: d.issues.filter((i) => i.candidateId === candidateId && i.resolution === 'Open').length,
      resumeId: d.resumes.find((r) => r.jdId === jdId && r.candidateId === candidateId)?.id,
    }
  })
}

/** Returns how many resumes were queued. Sample jobs get made-up scores for the sample candidates. */
export const runMatching = async (jdId: string) => {
  await getJd(jdId)
  if (!isSampleJd(jdId)) return (await api.runMatching(jdId)).queued
  return write((d) => {
    const jd = need(d.jds.find((j) => j.id === jdId), jdId)
    if (jd.status !== 'Active') throw new Error('Activate this JD before matching')
    const pool = d.candidates.filter((c) => c.status === 'Parsed' && !c.jdId && !d.matches.some((m) => m.jdId === jdId && m.candidateId === c.id))
    pool.forEach((c, i) => {
      const has = (s: string) => s.split(' / ').some((one) => c.skills.includes(one))
      const found = jd.mandatory.filter(has).length
      const mandatory = found === jd.mandatory.length ? 'Pass' : found ? 'Partial' : 'Fail'
      const score = (mandatory === 'Pass' ? 86 : mandatory === 'Partial' ? 68 : 45) - i
      const wanted = [...jd.mandatory, ...jd.preferred]
      d.matches.push({
        jdId, candidateId: c.id, score, mandatory,
        scores: { technical: score, experience: score, responsibilities: score, domain: score, education: score, certifications: score },
        evidence: wanted.map((skill) => has(skill)
          ? { skill, state: 'matched', snippet: c.original.skills, section: 'skills' }
          : { skill, state: 'missing', snippet: '', section: 'skills' }),
        gaps: wanted.filter((s) => !has(s)).map((s) => `${s} not evidenced`),
      })
    })
    if (pool.length) {
      jd.evaluated += pool.length
      jd.updatedAt = now()
    }
    return pool.length
  })
}

// ---------- validation ----------
export const listIssues = async (jdId: string, candidateId: string) => {
  await getJd(jdId)
  return read((d) => ({
    candidate: need(d.candidates.find((c) => c.id === candidateId), candidateId),
    jd: need(d.jds.find((j) => j.id === jdId), jdId),
    issues: d.issues.filter((i) => i.candidateId === candidateId),
    resumeId: d.resumes.find((r) => r.jdId === jdId && r.candidateId === candidateId)?.id,
  }))
}

export const resolveIssue = (id: string, resolution: Resolution, note: string, by: string) =>
  write((d) => {
    const i = need(d.issues.find((x) => x.id === id), id)
    if (resolution === 'Dismissed' && !note.trim()) throw new Error('Give a reason for dismissing this issue')
    Object.assign(i, { resolution, note })
    i.history.push({ by, at: now(), what: resolution === 'Open' ? 'Reopened' : resolution })
    return i
  })

export const assignFollowUp = (id: string, assignee: string, by: string) =>
  write((d) => {
    const i = need(d.issues.find((x) => x.id === id), id)
    i.assignedTo = assignee
    i.history.push({ by, at: now(), what: `Follow-up assigned to ${assignee}` })
    return i
  })

// ---------- optimization ----------
const view = (d: Db, r: Resume): ResumeView => {
  const m = d.matches.find((x) => x.jdId === r.jdId && x.candidateId === r.candidateId)
  return {
    ...r,
    candidate: need(d.candidates.find((c) => c.id === r.candidateId), r.candidateId),
    jd: need(d.jds.find((j) => j.id === r.jdId), r.jdId),
    initialScore: m?.score ?? 0, // from the match, which is never rewritten
    mandatory: m?.mandatory ?? 'Fail',
  }
}
const openFactual = (d: Db, candidateId: string) =>
  d.issues.filter((i) => i.candidateId === candidateId && i.resolution === 'Open' && i.severity !== 'Low').length

export const listResumes = (o: { status?: string; skip?: number } = {}) =>
  read((d) => page(d.resumes.filter((r) => !o.status || r.status === o.status).map((r) => view(d, r)), o.skip))

export const getResume = (id: string) =>
  read((d) => {
    const r = need(d.resumes.find((x) => x.id === id), id)
    // Wording a recruiter accepted during validation, offered in the builder until it is used.
    const suggestions = d.issues.filter((i) => i.candidateId === r.candidateId && i.severity === 'Low' && i.resolution === 'Corrected' && i.suggestion !== r.sections[i.section])
    return { ...view(d, r), openFactualIssues: openFactual(d, r.candidateId), suggestions }
  })

export const createResume = (jdId: string, candidateId: string) =>
  write((d) => {
    const found = d.resumes.find((r) => r.jdId === jdId && r.candidateId === candidateId)
    if (found) return found.id
    const c = need(d.candidates.find((x) => x.id === candidateId), candidateId)
    const m = need(d.matches.find((x) => x.jdId === jdId && x.candidateId === candidateId), 'Match')
    const id = `OPT-${d.seq.opt++}`
    d.resumes.push({
      id, jdId, candidateId, template: TEMPLATES[0], version: 1, status: 'Draft', sections: { ...c.original }, submissionId: '', updatedAt: now(),
      optimizedScore: Math.min(100, m.score + 2.75),
      markers: { summary: 'Source resume', education: 'Source resume', skills: 'Source resume', experience: 'Source resume' },
    })
    return id
  })

/** Any saved edit makes a new version. An approval or pending review belongs to the old version, so it is withdrawn. */
export const saveResume = (id: string, change: { sections?: Partial<ResumeText>; template?: string; confirmed?: boolean }) =>
  write((d) => {
    const r = need(d.resumes.find((x) => x.id === id), id)
    for (const [k, v] of Object.entries(change.sections ?? {}) as [keyof ResumeText, string][]) {
      if (v === r.sections[k]) continue
      r.sections[k] = v
      r.markers[k] = change.confirmed ? 'Recruiter-confirmed addition' : 'Source resume'
    }
    if (change.template) r.template = change.template
    const sub = d.submissions.find((s) => s.id === r.submissionId)
    if (sub && (sub.status === 'Pending' || sub.status === 'Approved')) sub.status = 'Invalidated'
    Object.assign(r, { version: r.version + 1, status: 'Draft', submissionId: '', updatedAt: now() })
    delete d.pdfs[r.id]
    return r
  })

/** Stands in for AI rewriting. It only ever proposes text already in the source resume, so it cannot invent facts. */
export const regenerateSection = (id: string, section: keyof ResumeText, instruction: string) =>
  read((d) => {
    const r = need(d.resumes.find((x) => x.id === id), id)
    const c = need(d.candidates.find((x) => x.id === r.candidateId), r.candidateId)
    return { instruction, text: c.original[section] }
  })

export const submitForApproval = (id: string, by: string) =>
  write((d) => {
    const r = need(d.resumes.find((x) => x.id === id), id)
    if (r.status !== 'Draft') throw new Error('Save a change first: only a draft can be submitted')
    if (openFactual(d, r.candidateId)) throw new Error('Resolve the high and medium factual issues first')
    const sid = `SUB-2026-${String(d.seq.sub++).padStart(4, '0')}`
    d.submissions.push({ id: sid, resumeId: r.id, resumeVersion: r.version, checksum: checksum(), status: 'Pending', submittedBy: by, submittedAt: now() })
    Object.assign(r, { status: 'Pending approval', submissionId: sid, updatedAt: now() })
    return sid
  })

// ---------- approvals ----------
const subView = (d: Db, id: string): SubmissionView => {
  const s = need(d.submissions.find((x) => x.id === id), id)
  const r = need(d.resumes.find((x) => x.id === s.resumeId), s.resumeId)
  return { ...s, resume: view(d, r), openFactualIssues: openFactual(d, r.candidateId) }
}

export const listSubmissions = (o: { status?: string; skip?: number } = {}) =>
  read((d) => page(
    d.submissions.filter((s) => !o.status || s.status === o.status).sort((a, b) => b.id.localeCompare(a.id)).map((s) => subView(d, s.id)),
    o.skip,
  ))

export const getSubmission = (id: string) => read((d) => subView(d, id))

export const decideSubmission = (id: string, decision: Decision, comments: string, by: string) =>
  write((d) => {
    const s = need(d.submissions.find((x) => x.id === id), id)
    if (s.status !== 'Pending') throw new Error('This submission has already been decided or withdrawn')
    if (decision !== 'Approved' && !comments.trim()) throw new Error('Comments are required to reject or request changes')
    Object.assign(s, { status: decision, decision: { by, at: now(), comments: comments.trim() } })
    Object.assign(need(d.resumes.find((r) => r.id === s.resumeId), s.resumeId), { status: decision, updatedAt: now() })
    return s
  })

// ---------- documents ----------
const slug = (s: string) => s.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '')

const doc = (d: Db, r: Resume): DocumentView => {
  const v = view(d, r)
  const base = [v.jd.customer, v.jd.title, v.candidate.name, `${Math.floor(v.candidate.experience)}Yrs`].map(slug).join('_')
  const clashes = Object.entries(d.pdfs).filter(([rid, p]) => rid !== r.id && p.fileName.startsWith(base)).length
  return {
    resume: v,
    fileName: d.pdfs[r.id]?.fileName ?? `${base}${clashes ? `_${clashes + 1}` : ''}.pdf`,
    approvalVersion: r.status === 'Approved' ? r.version : null,
    pdf: d.pdfs[r.id],
  }
}

export const listDocuments = (o: { skip?: number } = {}) =>
  read((d) => page([...d.resumes].sort((a, b) => Number(b.status === 'Approved') - Number(a.status === 'Approved')).map((r) => doc(d, r)), o.skip))

export const getDocument = (resumeId: string) => read((d) => doc(d, need(d.resumes.find((r) => r.id === resumeId), resumeId)))

export const generatePdf = (resumeId: string, options: PdfOptions) =>
  write((d) => {
    const r = need(d.resumes.find((x) => x.id === resumeId), resumeId)
    if (r.status !== 'Approved') throw new Error('Only an approved resume can be turned into a PDF')
    const pdf = { id: `PDF-${String(d.seq.pdf++).padStart(4, '0')}`, fileName: doc(d, r).fileName, generatedAt: now(), version: r.version, checksum: checksum(), options }
    d.pdfs[resumeId] = pdf
    return pdf
  })

// ---------- analytics ----------
/** Nothing is defined yet. */
export const getAnalytics = () => read((): null => null)
