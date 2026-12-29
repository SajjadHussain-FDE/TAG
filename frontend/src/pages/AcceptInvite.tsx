import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { SsoButtons } from '@/components/SsoButtons'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api } from '@/lib/api'

const MIN = 10 // keep in step with the server (auth.MIN_PASSWORD)

export default function AcceptInvite() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const nav = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (password && password.length < MIN) return setError(`Use at least ${MIN} characters.`)
    if (password !== confirm) return setError('Passwords do not match.')
    setBusy(true)
    setError('')
    try {
      await api.acceptInvite(token, password)
      toast.success('Invite accepted. Sign in to continue.')
      nav('/login', { replace: true })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <Card className="w-full max-w-sm gap-4 p-6">
        <div className="flex items-center gap-2 text-lg font-semibold"><Sparkles className="size-5" /> Join your team on TAG</div>
        {!token ? (
          <p className="text-sm text-red-600">This invite link is missing its token. Ask your Manager for a new one.</p>
        ) : (
          <form onSubmit={submit} className="grid gap-3">
            <SsoButtons invite={token} />
            <p className="text-sm text-muted-foreground">Choose a password. If you already have a TAG account, leave both fields empty to just join.</p>
            <div className="grid gap-1.5">
              <Label htmlFor="pw">Password</Label>
              <Input id="pw" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="pw2">Confirm password</Label>
              <Input id="pw2" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            </div>
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
            <Button type="submit" disabled={busy}>Accept invite</Button>
          </form>
        )}
        <Link to="/login" className="text-sm text-muted-foreground underline-offset-2 hover:underline">Back to sign in</Link>
      </Card>
    </div>
  )
}
