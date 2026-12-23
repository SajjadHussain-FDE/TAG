// Pipeline stages are per-company data (GET /workflow); a candidate's status is a stage key.
export type Status = string
export type StageKind = 'active' | 'won' | 'lost'
/** `goal`/`exit`/`actions`/`next` tell the AI agent how to work the step; all optional (no `actions` = every tool allowed, no `next` = the following step). */
export interface Stage { key: string; label: string; kind: StageKind; goal?: string; exit?: string; actions?: string[]; next?: string[] }
/** A saved hiring flow. `default` is the company default; `clients`/`jobs` count where it is used. */
export interface Flow { id: string; name: string; stages: Stage[]; clients: number; jobs: number }
export type Role = 'tenant_admin' | 'manager' | 'recruiter'
export const ROLES: { value: Role; label: string }[] = [
  { value: 'tenant_admin', label: 'Tenant admin' },
  { value: 'manager', label: 'Manager' },
  { value: 'recruiter', label: 'Recruiter' },
]
export const PAGE_SIZE = 25

export interface Page<T> { items: T[]; total: number; limit: number; skip: number }
export interface HiringManager { id: string; name: string; email: string; client_id?: string | null }
export interface CandidateRow {
  id: string; ref: string; name: string; email: string; role: string; status: Status
  hiring_manager_id: string | null; hiring_manager: string | null; owner_member_id: string | null
  job_id: string | null; job_title: string | null; client_name: string | null
  phone?: string; current_company?: string; experience_years?: number | null; source?: string; resume_file_id?: string | null
  docs_received: number; docs_total: number; next_interview: string | null
}
export interface Doc { id: string; name: string; received: boolean; last_requested_at: string | null }
export interface Interview {
  id: string; candidate_id: string; candidate_name?: string; starts_at: string; duration_min: number; status: string; interviewer: string | null; note: string
  round?: string; mode?: string; result?: 'pass' | 'fail' | 'hold' | null; feedback?: string
}
export interface OnboardingItem { id: string; title: string; done: boolean }
export interface Message { id: string; candidate_id: string; candidate_name?: string; direction: 'out' | 'in' | 'internal'; to_addr: string; subject: string; body: string; created_at: string }
export interface Activity { id: string; text: string; created_at: string; actor_id?: string | null; type?: 'stage' | 'feedback' | 'assign' | 'interview' | 'task' | 'note'; meta?: Record<string, unknown> }
export interface Fit { score: number; recommendation: 'advance' | 'hold' | 'reject'; strengths: string[]; gaps: string[]; summary: string }
export interface CandidateDetail extends Omit<CandidateRow, 'hiring_manager' | 'docs_received' | 'docs_total' | 'next_interview'> {
  analysis?: Fit | null; parsed_profile?: { summary: string; skills: string[] } | null; profile?: Record<string, unknown> | null
  hiring_manager: HiringManager | null; job: Job | null
  documents: Doc[]; interviews: Interview[]; onboarding: OnboardingItem[]; messages: Message[]; activities: Activity[]
}
export interface AgentAction { tool: string; args: Record<string, unknown>; result: string }
export interface AgentReply { reply: string; actions: AgentAction[] }

export interface Me { user: { id: string; email: string; name: string }; tenant: { id: string; name: string }; role: Role; capabilities: string[] }
export interface Person { id: string; name: string; email: string; role: Role }
export interface Team { id: string; name: string; status: 'active' | 'archived'; members: { member_id: string; team_role: 'lead' | 'member' }[] }
export interface OrgTree { teams: Team[]; reporting: { member_id: string; manager_id: string }[] }
export interface WorkloadRow { member_id: string; name: string; role: Role; candidates: Record<string, number>; open_jobs: number; open_tasks: number; overdue_tasks: number; activities_30d: number }
export interface Workload { members: WorkloadRow[]; unassigned: Record<string, number> }
export type Visibility = 'scoped' | 'open'
export interface Job {
  id: string; title: string; jd_text: string; client_name: string; client_id?: string | null; client_contact_id: string | null; jd_file_id?: string | null; flow_id?: string | null
  status: 'open' | 'on_hold' | 'closed'; owner_member_id: string; created_at: string; by_stage?: Record<string, number>
}
export interface Client { id: string; name: string; industry: string; notes: string; status: 'active' | 'inactive'; contacts: HiringManager[]; jobs: number; default_flow_id?: string | null }
export interface Dashboard {
  candidates: { total: number; by_stage: Record<string, number> }
  jobs: { id: string; title: string; client_name: string; status: string; by_stage: Record<string, number>; total: number; interviews: number; owner_member_id: string; created_at: string; flow_id: string | null }[]
  interviews: { upcoming: number; week: { id: string; starts_at: string; duration_min: number; round: string; mode: string; candidate_id: string; candidate_name: string; role: string }[] }
  /** Candidates still in progress, with their position (step of steps) in their own job's flow. */
  applicants: { id: string; name: string; role: string; client_name: string; status: string; stage_label: string; step: number; steps: number; stage_changed_at: string | null }[]
}
export interface JobDetail extends Job {
  distributions: { id: string; member_id: string | null; team_id: string | null }[]
  updates: { id: string; text: string; posted_by: string | null; at: string }[]
}
export interface AiAction {
  id: string; kind: string; status: string; summary: string; candidate_id: string | null; candidate_name?: string | null
  payload: { to?: string; subject?: string; body?: string; [k: string]: unknown }; error?: string | null; created_at: string; source: string
}
export interface Mailbox { id: string; provider: string; address: string; status: string; monitor_enabled: boolean; send_enabled: boolean; auto_send_allowed: boolean; mine: boolean; last_sync_at: string | null; watching?: number }
export interface AiSettings { auto: string[]; followup_after_hours: number; max_followups: number; daily_auto_cap: number; auto_allowed_kinds: string[] }
export interface EmailTemplate { key: string; subject: string; body: string; custom: boolean }
export interface Notification { id: string; text: string; read: boolean; at: string; candidate_id: string | null }
export interface LoginOut extends Me { token: string }
export interface Member {
  id: string; user_id: string; email: string | null; name: string | null; role: Role
  status: 'invited' | 'active' | 'deactivated'; last_login_at: string | null; created_at: string | null; invite_expires_at: string | null
}
export interface AuditEntry { id: string; action: string; target_type: string; target_id: string; at: string; meta?: Record<string, unknown> }
export interface MemberActivity { last_login_at: string | null; activities: Page<Activity>; audit: Page<AuditEntry> }

// The session token lives in sessionStorage (cleared when the tab closes). The tenant is NEVER sent by the client: the server
// derives it from this token's membership on every request.
const TOKEN_KEY = 'tag_token'
export const token = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}
let onUnauthorized: () => void = () => {}
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

export class ApiError extends Error {
  status: number
  detail?: unknown
  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

// A wrong password is also a 401: these must not trigger the global "session expired -> log out" handler.
const PUBLIC_PATHS = ['/auth/login', '/auth/accept-invite', '/auth/sso/session']

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const t = token.get()
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(t ? { Authorization: `Bearer ${t}` } : {}) },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    if (res.status === 401 && !PUBLIC_PATHS.includes(path)) onUnauthorized()
    const d = body?.detail
    throw new ApiError(res.status, typeof d === 'string' ? d : `${res.status} ${res.statusText}`, d)
  }
  return res.json()
}
async function raw(path: string, init: RequestInit): Promise<Response> {
  const t = token.get()
  const res = await fetch(`/api${path}`, { ...init, headers: { ...(t ? { Authorization: `Bearer ${t}` } : {}), ...init.headers } })
  if (!res.ok) {
    if (res.status === 401) onUnauthorized()
    const d = (await res.json().catch(() => null))?.detail
    throw new ApiError(res.status, typeof d === 'string' ? d : `${res.status} ${res.statusText}`, d)
  }
  return res
}
/** Files go as the raw request body (the server takes `?filename=`), so no multipart is needed. */
const upload = (path: string, file: File) => raw(`${path}?filename=${encodeURIComponent(file.name)}`, { method: 'PUT', body: file })
/** Downloads need the Authorization header, so fetch the bytes and hand them to the browser as a file. */
async function download(path: string, fallbackName: string) {
  const res = await raw(path, {})
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? fallbackName
  const url = URL.createObjectURL(await res.blob())
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  URL.revokeObjectURL(url)
}
const send = (method: string, body?: unknown) => ({ method, body: body === undefined ? undefined : JSON.stringify(body) })
const qs = (o: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
type PageQ = { limit?: number; skip?: number }

export const api = {
  login: (email: string, password: string, tenant_id?: string) => req<LoginOut>('/auth/login', send('POST', { email, password, tenant_id })),
  acceptInvite: (token: string, password: string) => req<{ ok: true }>('/auth/accept-invite', send('POST', { token, password })),
  me: () => req<Me>('/auth/me'),
  providers: () => req<Record<'google' | 'microsoft', boolean>>('/auth/providers'),
  ssoSession: (t: string, tenant_id?: string) => req<LoginOut>('/auth/sso/session', send('POST', { t, tenant_id })),

  candidates: (p: PageQ & { status?: string; role?: string; q?: string; job_id?: string }) => req<Page<CandidateRow>>(`/candidates${qs(p)}`),
  candidateRoles: () => req<string[]>('/candidates/roles'),
  candidate: (id: string) => req<CandidateDetail>(`/candidates/${id}`),
  hiringManagers: () => req<HiringManager[]>('/hiring-managers'),
  createCandidate: (b: { name: string; email: string; job_id: string; phone?: string; current_company?: string; experience_years?: number | null; source?: string }) =>
    req<CandidateRow>('/candidates', send('POST', b)),
  uploadResume: (id: string, file: File) => upload(`/candidates/${id}/resume`, file),
  downloadResume: (id: string) => download(`/candidates/${id}/resume`, 'resume'),
  addFeedback: (id: string, text: string, decision: 'approved' | 'rejected' | 'hold' | null) => req(`/candidates/${id}/feedback`, send('POST', { text, decision })),
  addInterview: (id: string, b: { starts_at: string; round: string; mode: string; interviewer: string }) => req(`/candidates/${id}/interviews`, send('POST', b)),
  updateInterview: (id: string, b: { status?: string; result?: string; feedback?: string }) => req(`/interviews/${id}`, send('PATCH', b)),

  workflow: () => req<{ stages: Stage[] }>('/workflow'),
  setWorkflow: (stages: Stage[]) => req('/workflow', send('PUT', { stages })),
  flows: () => req<Flow[]>('/workflow/flows'),
  createFlow: (name: string, stages: Stage[]) => req<{ id: string }>('/workflow/flows', send('POST', { name, stages })),
  saveFlow: (id: string, name: string, stages: Stage[]) => req(`/workflow/flows/${id}`, send('PUT', { name, stages })),
  deleteFlow: (id: string) => req(`/workflow/flows/${id}`, send('DELETE')),
  dashboard: () => req<Dashboard>('/dashboard'),
  clients: () => req<Client[]>('/clients'),
  createClient: (b: { name: string; industry: string; default_flow_id?: string }) => req<Client>('/clients', send('POST', b)),
  patchClient: (id: string, b: { default_flow_id: string }) => req(`/clients/${id}`, send('PATCH', b)),
  addContact: (id: string, b: { name: string; email: string }) => req(`/clients/${id}/contacts`, send('POST', b)),
  setStatus: (id: string, status: Status) => req(`/candidates/${id}/status`, send('PATCH', { status })),
  setDoc: (id: string, received: boolean) => req(`/documents/${id}`, send('PATCH', { received })),
  setOnboarding: (id: string, done: boolean) => req(`/onboarding/${id}`, send('PATCH', { done })),
  interviews: (p: PageQ & { from?: string; to?: string }) => req<Page<Interview>>(`/interviews${qs(p)}`),
  messages: (p: PageQ) => req<Page<Message>>(`/messages${qs(p)}`),
  chat: (message: string, candidate_id?: string) => req<AgentReply>('/agent/chat', send('POST', { message, candidate_id })),
  candidateReply: (candidate_id: string, message: string) =>
    req<AgentReply>('/agent/candidate-reply', send('POST', { candidate_id, message })),

  assignCandidate: (id: string, member_id: string | null) => req(`/candidates/${id}/assign`, send('POST', { member_id })),

  // Organisation (reads are scoped server-side to what the caller may see; writes are admin-only)
  people: () => req<Person[]>('/org/people'),
  orgTree: () => req<OrgTree>('/org/tree'),
  workload: () => req<Workload>('/org/workload'),
  visibility: () => req<{ visibility_policy: Visibility }>('/org/settings'),
  setVisibility: (visibility_policy: Visibility) => req('/org/settings', send('PUT', { visibility_policy })),
  createTeam: (name: string) => req('/org/teams', send('POST', { name })),
  patchTeam: (id: string, b: { name?: string; status?: 'active' | 'archived' }) => req(`/org/teams/${id}`, send('PATCH', b)),
  setTeamMember: (team: string, member: string, team_role: 'lead' | 'member') => req(`/org/teams/${team}/members/${member}`, send('PUT', { team_role })),
  removeTeamMember: (team: string, member: string) => req(`/org/teams/${team}/members/${member}`, send('DELETE')),
  setReporting: (member: string, manager_ids: string[]) => req(`/org/members/${member}/reporting`, send('PUT', { manager_ids })),

  jobs: (p: PageQ) => req<Page<Job>>(`/jobs${qs(p)}`),
  job: (id: string) => req<JobDetail>(`/jobs/${id}`),
  createJob: (b: { title: string; jd_text: string; client_id: string | null; client_contact_id: string | null; flow_id?: string }) => req<Job>('/jobs', send('POST', b)),
  uploadJd: (id: string, file: File) => upload(`/jobs/${id}/jd-file`, file),
  downloadJd: (id: string) => download(`/jobs/${id}/jd-file`, 'jd'),
  patchJob: (id: string, b: { status?: Job['status']; flow_id?: string; remap?: Record<string, string> }) => req(`/jobs/${id}`, send('PATCH', b)),
  distributeJob: (id: string, b: { member_ids?: string[]; team_ids?: string[] }) => req(`/jobs/${id}/distribute`, send('POST', b)),
  postJobUpdate: (id: string, text: string) => req(`/jobs/${id}/updates`, send('POST', { text })),

  // AI agent: approvals, mailboxes, rules, notifications
  aiActions: (status: string, p: PageQ) => req<Page<AiAction>>(`/ai/actions${qs({ status, ...p })}`),
  approveAction: (id: string, edit?: { subject?: string; body?: string }) => req<AiAction>(`/ai/actions/${id}/approve`, send('POST', edit ?? {})),
  rejectAction: (id: string, reason = '') => req(`/ai/actions/${id}/reject`, send('POST', { reason })),
  aiSettings: () => req<AiSettings>('/ai/settings'),
  putAiSettings: (b: Partial<Omit<AiSettings, 'auto_allowed_kinds'>>) => req<AiSettings>('/ai/settings', send('PUT', b)),
  mailboxes: () => req<Mailbox[]>('/mailboxes'),
  mailboxProviders: () => req<{ google: boolean; microsoft: boolean; key_set: boolean }>('/mailboxes/providers'),
  syncMailbox: (id: string) => req<{ stored: number }>(`/mailboxes/${id}/sync`, send('POST')),
  connectMailbox: (provider: string) => req<{ url: string }>(`/mailboxes/connect/${provider}`, send('POST')),
  mailboxCallback: (code: string, state: string) => req<Mailbox>('/mailboxes/callback', send('POST', { code, state })),
  setMailbox: (id: string, b: Partial<Pick<Mailbox, 'monitor_enabled' | 'send_enabled' | 'auto_send_allowed'>>) => req<Mailbox>(`/mailboxes/${id}`, send('PATCH', b)),
  disconnectMailbox: (id: string) => req(`/mailboxes/${id}`, send('DELETE')),
  analyzeCandidate: (id: string) => req<Fit>(`/candidates/${id}/analyze`, send('POST')),
  parseResume: (id: string) => req(`/candidates/${id}/parse-resume`, send('POST')),
  draftOutreach: (id: string, template: 'outreach' | 'followup' | 'update', note: string) => req<AiAction>(`/candidates/${id}/outreach`, send('POST', { template, note })),
  templates: () => req<EmailTemplate[]>('/ai/templates'),
  putTemplate: (key: string, b: { subject: string; body: string }) => req(`/ai/templates/${key}`, send('PUT', b)),
  notifications: () => req<Page<Notification> & { unread: number }>('/notifications?limit=30'),
  readNotifications: () => req('/notifications/read', send('POST')),
  // Tenant Admin (the server rejects everyone else, and only ever shows the caller's own team)
  members: (p: PageQ) => req<Page<Member>>(`/admin/members${qs(p)}`),
  invite: (b: { email: string; name: string; role: Role }) => req<Member & { invite_token: string }>('/admin/members/invite', send('POST', b)),
  setRole: (id: string, role: Role) => req(`/admin/members/${id}`, send('PATCH', { role })),
  deactivate: (id: string) => req(`/admin/members/${id}/deactivate`, send('POST')),
  reactivate: (id: string) => req(`/admin/members/${id}/reactivate`, send('POST')),
  removeMember: (id: string) => req(`/admin/members/${id}`, send('DELETE')),
  memberActivity: (id: string, p: PageQ) => req<MemberActivity>(`/admin/members/${id}/activity${qs(p)}`),
}

export const fmtWhen = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
