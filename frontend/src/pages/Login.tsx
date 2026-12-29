import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { SsoButtons, ssoErrorText } from '@/components/SsoButtons'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ApiError } from '@/lib/api'
import { useAuth } from '@/lib/auth'

interface TenantChoice { id: string; name: string }

export default function Login() {
  const { me, login } = useAuth()
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [choices, setChoices] = useState<TenantChoice[] | null>(null)
  const [error, setError] = useState(ssoErrorText(useSearchParams()[0].get('sso_error')))
  const [busy, setBusy] = useState(false)

  if (me) return <Navigate to={from} replace />

  const submit = async (tenantId?: string) => {
    setBusy(true)
    setError('')
    try {
      await login(email, password, tenantId)
      nav(from, { replace: true })
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { code?: string; tenants?: TenantChoice[] } | undefined) : undefined
      if (e instanceof ApiError && e.status === 409 && d?.code === 'choose_tenant' && d.tenants) setChoices(d.tenants)
      else setError(e instanceof ApiError && e.status === 401 ? 'Wrong email or password.' : (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    setChoices(null)
    void submit()
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <Card className="w-full max-w-sm gap-4 p-6">
        <div className="flex items-center gap-2 text-lg font-semibold"><Sparkles className="size-5" /> TAG</div>
        {choices ? (
          <div className="grid gap-2">
            <p className="text-sm text-muted-foreground">Your account belongs to more than one company. Which one?</p>
            {choices.map((t) => (
              <Button key={t.id} variant="outline" disabled={busy} onClick={() => submit(t.id)}>{t.name}</Button>
            ))}
            <Button variant="ghost" size="sm" onClick={() => setChoices(null)}>Back</Button>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="grid gap-3">
            <SsoButtons />
            <div className="grid gap-1.5">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" autoComplete="username" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
            <Button type="submit" disabled={busy || !email || !password}>Sign in</Button>
            <p className="text-xs text-muted-foreground">Accounts are created by your company's Manager. Use the invite link you were sent.</p>
          </form>
        )}
      </Card>
    </div>
  )
}
