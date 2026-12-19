// Platform operator API. The session is an HttpOnly cookie the browser sends by itself: nothing is ever stored in
// localStorage/sessionStorage here, and the tenant app's token is never read or sent.
export interface Page<T> { items: T[]; total: number; limit: number; skip: number }
export interface OperatorMe { email: string; name: string; recovery_codes_left: number }
export interface Company {
  id: string; name: string; status: 'active' | 'suspended'; created_at: string | null
  members: number; members_by_status: { active: number; invited: number; deactivated: number }; candidates: number
}
export interface CompanyMember {
  id: string; email: string | null; name: string | null; role: string; status: 'invited' | 'active' | 'deactivated'
  last_login_at: string | null; invite_expires_at: string | null
}
export interface CompanyDetail extends Company { members_list: CompanyMember[] }
export interface AuditRow {
  id: string; action: string; operator_email: string; target: string | null; meta: Record<string, unknown>; ip: string; user_agent: string; at: string
}
export interface InviteOut { invite_url: string; invite_days: number }

export class PlatformError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onSignedOut: () => void = () => {}
export const setSignedOutHandler = (fn: () => void) => { onSignedOut = fn }
// A 401 here is an expected answer ("not signed in"), not "your session just ended": don't reload for it. Reloading on the
// /me probe would loop forever, since a signed-out page asks /me on every load.
const NO_SESSION_PATHS = ['/me', '/login', '/enroll/begin', '/enroll/complete']

async function req<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch(`/api/platform${path}`, {
    method,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'tag-platform' }, // CSRF defence the server requires
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    const d = (await res.json().catch(() => null))?.detail
    if (res.status === 401 && !NO_SESSION_PATHS.includes(path)) onSignedOut()
    throw new PlatformError(res.status, typeof d === 'string' ? d : res.status === 404 ? 'Not available' : `${res.status} ${res.statusText}`)
  }
  return res.json()
}
const qs = (p: { limit: number; skip: number }) => `?limit=${p.limit}&skip=${p.skip}`

export const papi = {
  enrolBegin: (token: string) => req<{ email: string; secret: string; otpauth_uri: string }>('/enroll/begin', 'POST', { token }),
  enrolComplete: (token: string, password: string, code: string) => req<{ recovery_codes: string[] }>('/enroll/complete', 'POST', { token, password, code }),
  login: (b: { email: string; password: string; code?: string; recovery_code?: string }) => req<OperatorMe>('/login', 'POST', b),
  logout: () => req<{ ok: true }>('/logout', 'POST'),
  me: () => req<OperatorMe>('/me'),
  companies: (p: { limit: number; skip: number }) => req<Page<Company>>(`/tenants${qs(p)}`),
  company: (id: string) => req<CompanyDetail>(`/tenants/${encodeURIComponent(id)}`),
  createCompany: (b: { name: string; admin_email: string; admin_name: string }) =>
    req<InviteOut & { tenant: { id: string; name: string } }>('/tenants', 'POST', b),
  reissue: (tid: string, mid: string) => req<InviteOut>(`/tenants/${encodeURIComponent(tid)}/members/${encodeURIComponent(mid)}/reissue-invite`, 'POST'),
  setStatus: (tid: string, action: 'suspend' | 'resume', code: string) =>
    req<{ id: string; status: string }>(`/tenants/${encodeURIComponent(tid)}/${action}`, 'POST', { code }),
  audit: (p: { limit: number; skip: number }) => req<Page<AuditRow>>(`/audit${qs(p)}`),
}

export const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : '—')
