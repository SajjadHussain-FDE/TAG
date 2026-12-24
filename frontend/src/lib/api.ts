export type Role = 'tenant_admin' | 'manager' | 'recruiter'
export const ROLES: { value: Role; label: string }[] = [
  { value: 'tenant_admin', label: 'Tenant admin' },
  { value: 'manager', label: 'Manager' },
  { value: 'recruiter', label: 'Recruiter' },
]
export const PAGE_SIZE = 25

export interface Page<T> { items: T[]; total: number; limit: number; skip: number }
export interface Me { user: { id: string; email: string; name: string }; tenant: { id: string; name: string }; role: Role; capabilities: string[] }
export interface Mailbox { id: string; provider: string; address: string; status: string; send_enabled: boolean; mine: boolean }
export interface LoginOut extends Me { token: string }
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
