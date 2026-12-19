export const STATUSES = ['applied', 'screening', 'interview', 'offer', 'onboarding', 'hired', 'rejected'] as const
export type Status = (typeof STATUSES)[number]
export type Role = 'tenant_admin' | 'recruiter'
export const ROLES: { value: Role; label: string }[] = [
  { value: 'tenant_admin', label: 'Tenant admin' },
  { value: 'recruiter', label: 'Recruiter' },
]
export const PAGE_SIZE = 25

export interface Page<T> { items: T[]; total: number; limit: number; skip: number }
export interface HiringManager { id: string; name: string; email: string }
export interface CandidateRow {
  id: string; ref: string; name: string; email: string; role: string; status: Status
  hiring_manager_id: string | null; hiring_manager: string | null
  docs_received: number; docs_total: number; next_interview: string | null
}
export interface Doc { id: string; name: string; received: boolean; last_requested_at: string | null }
export interface Interview { id: string; candidate_id: string; candidate_name?: string; starts_at: string; duration_min: number; status: string; interviewer: string | null; note: string }
export interface OnboardingItem { id: string; title: string; done: boolean }
export interface Message { id: string; candidate_id: string; candidate_name?: string; direction: 'out' | 'in' | 'internal'; to_addr: string; subject: string; body: string; created_at: string }
export interface Activity { id: string; text: string; created_at: string; actor_id?: string | null }
export interface CandidateDetail extends Omit<CandidateRow, 'hiring_manager' | 'docs_received' | 'docs_total' | 'next_interview'> {
  hiring_manager: HiringManager | null
  documents: Doc[]; interviews: Interview[]; onboarding: OnboardingItem[]; messages: Message[]; activities: Activity[]
}
export interface AgentAction { tool: string; args: Record<string, unknown>; result: string }
export interface AgentReply { reply: string; actions: AgentAction[] }

export interface Me { user: { id: string; email: string; name: string }; tenant: { id: string; name: string }; role: Role }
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

  candidates: (p: PageQ & { status?: string; role?: string; q?: string }) => req<Page<CandidateRow>>(`/candidates${qs(p)}`),
  candidateRoles: () => req<string[]>('/candidates/roles'),
  candidate: (id: string) => req<CandidateDetail>(`/candidates/${id}`),
  hiringManagers: () => req<HiringManager[]>('/hiring-managers'),
  createCandidate: (b: { name: string; email: string; role: string; hiring_manager_id: string | null }) =>
    req<CandidateRow>('/candidates', send('POST', b)),
  setStatus: (id: string, status: Status) => req(`/candidates/${id}/status`, send('PATCH', { status })),
  setDoc: (id: string, received: boolean) => req(`/documents/${id}`, send('PATCH', { received })),
  setOnboarding: (id: string, done: boolean) => req(`/onboarding/${id}`, send('PATCH', { done })),
  interviews: (p: PageQ & { from?: string; to?: string }) => req<Page<Interview>>(`/interviews${qs(p)}`),
  messages: (p: PageQ) => req<Page<Message>>(`/messages${qs(p)}`),
  chat: (message: string) => req<AgentReply>('/agent/chat', send('POST', { message })),
  candidateReply: (candidate_id: string, message: string) =>
    req<AgentReply>('/agent/candidate-reply', send('POST', { candidate_id, message })),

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
