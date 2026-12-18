export const STATUSES = ['applied', 'screening', 'interview', 'offer', 'onboarding', 'hired', 'rejected'] as const
export type Status = (typeof STATUSES)[number]

export interface HiringManager { id: string; name: string; email: string }
export interface CandidateRow {
  id: string; name: string; email: string; role: string; status: Status
  hiring_manager_id: string | null; hiring_manager: string | null
  docs_received: number; docs_total: number; next_interview: string | null
}
export interface Doc { id: string; name: string; received: boolean; last_requested_at: string | null }
export interface Interview { id: string; candidate_id: string; candidate_name?: string; starts_at: string; duration_min: number; status: string; interviewer: string | null; note: string }
export interface OnboardingItem { id: string; title: string; done: boolean }
export interface Message { id: string; candidate_id: string; candidate_name?: string; direction: 'out' | 'in' | 'internal'; to_addr: string; subject: string; body: string; created_at: string }
export interface Activity { id: string; text: string; created_at: string }
export interface CandidateDetail extends Omit<CandidateRow, 'hiring_manager' | 'docs_received' | 'docs_total' | 'next_interview'> {
  hiring_manager: HiringManager | null
  documents: Doc[]; interviews: Interview[]; onboarding: OnboardingItem[]; messages: Message[]; activities: Activity[]
}
export interface AgentAction { tool: string; args: Record<string, unknown>; result: string }
export interface AgentReply { reply: string; actions: AgentAction[] }

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(body?.detail ?? `${res.status} ${res.statusText}`)
  }
  return res.json()
}
const send = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) })

export const api = {
  candidates: () => req<CandidateRow[]>('/candidates'),
  candidate: (id: string) => req<CandidateDetail>(`/candidates/${id}`),
  hiringManagers: () => req<HiringManager[]>('/hiring-managers'),
  createCandidate: (b: { name: string; email: string; role: string; hiring_manager_id: string | null }) =>
    req<CandidateRow>('/candidates', send('POST', b)),
  setStatus: (id: string, status: Status) => req(`/candidates/${id}/status`, send('PATCH', { status })),
  setDoc: (id: string, received: boolean) => req(`/documents/${id}`, send('PATCH', { received })),
  setOnboarding: (id: string, done: boolean) => req(`/onboarding/${id}`, send('PATCH', { done })),
  interviews: () => req<Interview[]>('/interviews'),
  messages: () => req<Message[]>('/messages'),
  chat: (message: string) => req<AgentReply>('/agent/chat', send('POST', { message })),
  candidateReply: (candidate_id: string, message: string) =>
    req<AgentReply>('/agent/candidate-reply', send('POST', { candidate_id, message })),
}

export const fmtWhen = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
