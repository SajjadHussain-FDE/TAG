import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, LogOut, ScrollText, ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Toaster } from '@/components/ui/sonner'
import { papi, PlatformError, setSignedOutHandler } from './api'
import Audit from './Audit'
import Companies from './Companies'

export default function PlatformApp() {
  const qc = useQueryClient()
  // An enrolment link carries its token in the fragment (never sent to a server). Read it once, then wipe it from the address bar.
  const [enrolToken, setEnrolToken] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('enroll'))
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, '', window.location.pathname)
  }, [])
  const me = useQuery({ queryKey: ['me'], queryFn: papi.me, enabled: !enrolToken })
  // Session ended (expired, revoked, or signed out): a full reload drops every cached response and shows the sign-in form.
  useEffect(() => setSignedOutHandler(restart), [])

  let body: ReactNode
  if (enrolToken) body = <Enrol token={enrolToken} onDone={() => setEnrolToken(null)} />
  else if (me.isLoading) body = <Centered><p className="text-sm text-muted-foreground">Loading…</p></Centered>
  else if (me.error instanceof PlatformError && me.error.status === 404) body = <Centered><p className="text-sm">The platform dashboard is not available here.</p></Centered>
  else if (!me.data) body = <Login onDone={() => qc.invalidateQueries({ queryKey: ['me'] })} />
  else body = <Dashboard email={me.data.email} recoveryLeft={me.data.recovery_codes_left} />
  return (
    <>
      {body}
      <Toaster richColors />
    </>
  )
}

const restart = () => window.location.replace('/platform.html')

function Centered({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <Card className="w-full max-w-sm gap-4 p-6">
        <div className="flex items-center gap-2 text-lg font-semibold"><ShieldCheck className="size-5" /> TAG Platform</div>
        {children}
      </Card>
    </div>
  )
}

function Field({ id, label, ...p }: { id: string; label: string } & React.ComponentProps<typeof Input>) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} {...p} />
    </div>
  )
}

function Login({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ email: '', password: '', code: '', recovery: '' })
  const [useRecovery, setUseRecovery] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await papi.login({ email: f.email, password: f.password, ...(useRecovery ? { recovery_code: f.recovery } : { code: f.code }) })
      onDone()
    } catch (err) {
      setError(err instanceof PlatformError && err.status === 401
        ? 'Sign-in failed. Check your details and use a new code. Repeated failures lock the account for 15 minutes.'
        : (err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Centered>
      <form onSubmit={submit} className="grid gap-3">
        <p className="text-sm text-muted-foreground">Platform operators only. Company Managers and recruiters sign in on the main app.</p>
        <Field id="email" label="Email" type="email" autoComplete="username" autoFocus value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <Field id="pw" label="Password" type="password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        {useRecovery ? (
          <Field id="rc" label="Recovery code" autoComplete="off" value={f.recovery} onChange={(e) => setF({ ...f, recovery: e.target.value })} />
        ) : (
          <Field id="code" label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
        )}
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <Button type="submit" disabled={busy || !f.email || !f.password || !(useRecovery ? f.recovery : f.code)}>Sign in</Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setUseRecovery(!useRecovery)}>
          {useRecovery ? 'Use the authenticator app instead' : 'Lost your phone? Use a recovery code'}
        </Button>
      </form>
    </Centered>
  )
}

function Enrol({ token, onDone }: { token: string; onDone: () => void }) {
  const begin = useQuery({ queryKey: ['enrol', token], queryFn: () => papi.enrolBegin(token), staleTime: Infinity })
  const [f, setF] = useState({ password: '', confirm: '', code: '' })
  const [codes, setCodes] = useState<string[] | null>(null)
  const [error, setError] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (f.password.length < 14) return setError('Use at least 14 characters.')
    if (f.password !== f.confirm) return setError('Passwords do not match.')
    setError('')
    try {
      setCodes((await papi.enrolComplete(token, f.password, f.code)).recovery_codes)
    } catch (err) {
      setError((err as Error).message)
    }
  }
  if (begin.error) return <Centered><p role="alert" className="text-sm text-red-600">{(begin.error as Error).message}</p></Centered>
  if (!begin.data) return <Centered><p className="text-sm text-muted-foreground">Loading…</p></Centered>
  if (codes)
    return (
      <Centered>
        <p className="text-sm font-medium">Save these recovery codes now. They are shown only once, and each works once if you lose your phone.</p>
        <pre className="rounded-md bg-muted p-3 text-sm">{codes.join('\n')}</pre>
        <Button variant="outline" onClick={() => navigator.clipboard.writeText(codes.join('\n'))}>Copy codes</Button>
        <Button onClick={onDone}>I've saved them, continue to sign in</Button>
      </Centered>
    )
  return (
    <Centered>
      <form onSubmit={submit} className="grid gap-3">
        <p className="text-sm">Set up <span className="font-medium">{begin.data.email}</span></p>
        <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
          <li>In Google or Microsoft Authenticator, add an account manually ("enter a setup key"), time-based, with this key:</li>
        </ol>
        <code className="break-all rounded-md bg-muted p-2 text-center font-mono text-sm tracking-wider">{begin.data.secret.match(/.{1,4}/g)?.join(' ')}</code>
        <p className="text-sm text-muted-foreground">2. Choose a password and enter the 6-digit code the app shows.</p>
        <Field id="npw" label="New password (14+ characters)" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <Field id="npw2" label="Confirm password" type="password" autoComplete="new-password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} />
        <Field id="ncode" label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <Button type="submit" disabled={!f.password || f.code.length !== 6}>Finish setup</Button>
      </form>
    </Centered>
  )
}

function Dashboard({ email, recoveryLeft }: { email: string; recoveryLeft: number }) {
  const [tab, setTab] = useState<'companies' | 'audit'>('companies')
  const signOut = async () => {
    await papi.logout().catch(() => {})
    restart()
  }
  const items = [{ key: 'companies', label: 'Companies', icon: Building2 }, { key: 'audit', label: 'Audit log', icon: ScrollText }] as const
  return (
    <div className="flex min-h-screen bg-muted/30">
      <aside className="hidden w-56 shrink-0 flex-col border-r bg-background p-4 md:flex">
        <div className="mb-6 flex items-center gap-2 px-2 text-lg font-semibold"><ShieldCheck className="size-5" /> TAG Platform</div>
        <nav className="grid gap-1">
          {items.map(({ key, label, icon: Icon }) => (
            <button key={key} onClick={() => setTab(key)}
              className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm ${tab === key ? 'bg-muted font-medium' : 'text-muted-foreground hover:bg-muted/60'}`}>
              <Icon className="size-4" /> {label}
            </button>
          ))}
        </nav>
      </aside>
      <main className="flex-1">
        <header className="flex items-center justify-between border-b bg-background px-6 py-3">
          <div className="text-sm"><span className="font-medium">Platform operator</span> <span className="text-muted-foreground">· sessions last 30 minutes</span></div>
          <div className="flex items-center gap-3">
            {recoveryLeft <= 2 && <span className="text-sm text-amber-700">{recoveryLeft} recovery codes left: ask for a reset</span>}
            <span className="hidden text-sm text-muted-foreground sm:inline">{email}</span>
            <Button variant="outline" onClick={signOut}><LogOut /> Sign out</Button>
          </div>
        </header>
        <div className="p-6">{tab === 'companies' ? <Companies /> : <Audit />}</div>
      </main>
    </div>
  )
}
