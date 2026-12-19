import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ApiError, api } from '@/lib/api'
import { useAuth } from '@/lib/auth'

interface TenantChoice { id: string; name: string }

// The server redirects here with a short-lived hand-off token in the URL fragment (never sent to any server). Trade it for a session.
export default function SsoComplete() {
  const { completeLogin } = useAuth()
  const nav = useNavigate()
  const [t] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('t'))
  const [choices, setChoices] = useState<TenantChoice[] | null>(null)
  const [error, setError] = useState(t ? '' : 'This sign-in link is missing its token.')

  const trade = (tenantId?: string) => {
    if (!t) return
    api.ssoSession(t, tenantId)
      .then((out) => { completeLogin(out); nav('/', { replace: true }) })
      .catch((e) => {
        const d = e instanceof ApiError ? (e.detail as { code?: string; tenants?: TenantChoice[] } | undefined) : undefined
        if (e instanceof ApiError && e.status === 409 && d?.code === 'choose_tenant' && d.tenants) setChoices(d.tenants)
        else setError(e instanceof ApiError && e.status === 401 ? 'Sign-in expired or your access was removed. Please try again.' : (e as Error).message)
      })
  }

  useEffect(() => {
    window.history.replaceState(null, '', window.location.pathname) // keep the token out of the address bar and history
    trade()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <Card className="w-full max-w-sm gap-4 p-6">
        <div className="flex items-center gap-2 text-lg font-semibold"><Sparkles className="size-5" /> TAG</div>
        {error ? (
          <>
            <p role="alert" className="text-sm text-red-600">{error}</p>
            <Link to="/login" className="text-sm underline-offset-2 hover:underline">Back to sign in</Link>
          </>
        ) : choices ? (
          <div className="grid gap-2">
            <p className="text-sm text-muted-foreground">Your account belongs to more than one company. Which one?</p>
            {choices.map((c) => <Button key={c.id} variant="outline" onClick={() => trade(c.id)}>{c.name}</Button>)}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Signing you in…</p>
        )}
      </Card>
    </div>
  )
}
