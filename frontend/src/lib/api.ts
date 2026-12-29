import type { Candidate, CandidateSource, Extraction, Jd, JdInput, JdStatus, RankedMatch, RankingState, UploadResult, Formatted, TrackerField, TrackerRow, ProfilePreview } from '@/services/types'

export type Role = 'tenant_admin' | 'manager' | 'recruiter'
export const ROLES: { value: Role; label: string }[] = [
  { value: 'tenant_admin', label: 'Manager' },
  { value: 'recruiter', label: 'Recruiter' },
]
/** `manager` is an older stored name for the same role. */
export const roleLabel = (r: string) => (r === 'recruiter' ? 'Recruiter' : 'Manager')
export const PAGE_SIZE = 25

export interface Page<T> { items: T[]; total: number; limit: number; skip: number }
export interface Me { user: { id: string; email: string; name: string }; tenant: { id: string; name: string }; role: Role; capabilities: string[] }
export interface Mailbox { id: string; provider: string; address: string; status: string; send_enabled: boolean; mine: boolean }
export interface LoginOut extends Me { token: string }
export interface TeamBoard { members: { id: string; name: string; active: boolean; jds: Jd[] }[]; unassigned: Jd[] }
export interface Member {
  id: string; user_id: string; email: string | null; name: string | null; role: Role
  status: 'invited' | 'active' | 'deactivated'; last_login_at: string | null; created_at: string | null; invite_expires_at: string | null
}
export interface AuditEntry { id: string; action: string; target_type: string; target_id: string; at: string; meta?: Record<string, unknown> }
export interface MemberActivity { last_login_at: string | null; audit: Page<AuditEntry> }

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

async function call(path: string, init?: RequestInit): Promise<Response> {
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
  return res
}
const req = async <T>(path: string, init?: RequestInit): Promise<T> => (await call(path, init)).json()
const send = (method: string, body?: unknown) => ({ method, body: body === undefined ? undefined : JSON.stringify(body) })
const qs = (o: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
type PageQ = { limit?: number; skip?: number }

export const api = {
  jds: (q: PageQ & { q?: string; status?: string }) => req<Page<Jd>>(`/jds${qs(q)}`),
  teamBoard: () => req<TeamBoard>('/team'),
  jdMembers: () => req<{ items: { id: string; name: string }[] }>('/jds/members'),
  setJdOwner: (id: string, ownerId: string) => req<Jd>(`/jds/${id}/owner`, send('POST', { ownerId })),
  jd: (id: string) => req<Jd>(`/jds/${id}`),
  clearJds: () => req<{ deleted: number }>('/jds', { method: 'DELETE' }),
  createJd: (b: JdInput) => req<Jd>('/jds', send('POST', b)),
  updateJd: (id: string, b: JdInput) => req<Jd>(`/jds/${id}`, send('PUT', b)),
  setJdStatus: (id: string, status: JdStatus) => req<Jd>(`/jds/${id}/status`, send('POST', { status })),
  extractJd: (text: string) => req<Extraction>('/jds/extract', send('POST', { text })),
  readJdFile: (file: File) => req<{ fileName: string; text: string }>(`/jds/read-file${qs({ filename: file.name })}`, { method: 'POST', body: file }),
  resumes: (q: PageQ & { jd?: string; status?: string }) => req<Page<Candidate> & { pending: number }>(`/resumes${qs(q)}`),
  resume: (id: string) => req<Candidate>(`/resumes/${id}`),
  uploadResume: (jd: string, source: CandidateSource, file: File) =>
    req<UploadResult>(`/resumes${qs({ jd, source, filename: file.name })}`, { method: 'PUT', body: file }),
  correctResume: (id: string, b: Pick<Candidate, 'name' | 'email' | 'phone'>) => req<Candidate>(`/resumes/${id}`, send('PATCH', b)),
  retryResume: (id: string) => req<Candidate>(`/resumes/${id}/retry`, send('POST')),
  resumeFile: async (id: string) => (await call(`/resumes/${id}/file`)).blob(),
  matches: (jd: string) => req<{ items: RankedMatch[] } & RankingState>(`/matches/${jd}`),
  match: (jd: string, id: string) => req<RankedMatch & { text: string }>(`/matches/${jd}/${id}`),
  runMatching: (jd: string) => req<{ queued: number }>(`/matches/${jd}/run`, send('POST')),
  selectMatches: (jd: string, ids: string[], selected: boolean) => req<{ updated: number }>(`/matches/${jd}/selection`, send('POST', { ids, selected })),
  tracker: (jd: string) => req<{ items: TrackerRow[] }>(`/tracker/${jd}`),
  saveTracker: (jd: string, id: string, cells: Partial<Record<TrackerField, string>>) => req<TrackerRow>(`/tracker/${jd}/${id}`, send('PATCH', cells)),
  formatted: (jd: string) => req<{ items: Formatted[] }>(`/format/${jd}`),
  runFormat: (jd: string, o: { again?: boolean; auto?: boolean } = {}) => req<{ queued: number }>(`/format/${jd}/run${qs({ again: o.again ? 'true' : '', auto: o.auto ? 'true' : '' })}`, send('POST')),
  profileZip: async (jd: string) => (await call(`/format/${jd}/files`)).blob(),
  profile: (jd: string, id: string) => req<ProfilePreview>(`/format/${jd}/${id}`),
  undoFormat: (jd: string, id: string, undo: number[]) => req<{ ok: true }>(`/format/${jd}/${id}`, send('PATCH', { undo })),
  profileFile: async (jd: string, id: string) => (await call(`/format/${jd}/${id}/file`)).blob(),
  login: (email: string, password: string, tenant_id?: string) => req<LoginOut>('/auth/login', send('POST', { email, password, tenant_id })),
  acceptInvite: (token: string, password: string) => req<{ ok: true }>('/auth/accept-invite', send('POST', { token, password })),
  me: () => req<Me>('/auth/me'),
  providers: () => req<Record<'google' | 'microsoft', boolean>>('/auth/providers'),
  ssoSession: (t: string, tenant_id?: string) => req<LoginOut>('/auth/sso/session', send('POST', { t, tenant_id })),

  mailboxes: () => req<Mailbox[]>('/mailboxes'),
  mailboxProviders: () => req<{ google: boolean; microsoft: boolean; key_set: boolean }>('/mailboxes/providers'),
  connectMailbox: (provider: string) => req<{ url: string }>(`/mailboxes/connect/${provider}`, send('POST')),
  mailboxCallback: (code: string, state: string) => req<Mailbox>('/mailboxes/callback', send('POST', { code, state })),
  setMailbox: (id: string, b: Partial<Pick<Mailbox, 'send_enabled'>>) => req<Mailbox>(`/mailboxes/${id}`, send('PATCH', b)),
  disconnectMailbox: (id: string) => req(`/mailboxes/${id}`, send('DELETE')),
  // Tenant Admin (the server rejects everyone else, and only ever shows the caller's own team)
  members: (p: PageQ) => req<Page<Member>>(`/admin/members${qs(p)}`),
  invite: (b: { email: string; name: string; role: Role }) => req<Member & { invite_token: string }>('/admin/members/invite', send('POST', b)),
  setRole: (id: string, role: Role) => req(`/admin/members/${id}`, send('PATCH', { role })),
  deactivate: (id: string) => req(`/admin/members/${id}/deactivate`, send('POST')),
  reactivate: (id: string) => req(`/admin/members/${id}/reactivate`, send('POST')),
  removeMember: (id: string) => req(`/admin/members/${id}`, send('DELETE')),
  memberActivity: (id: string, p: PageQ) => req<MemberActivity>(`/admin/members/${id}/activity${qs(p)}`),
}
