import { useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { api, type Mailbox } from '@/lib/api'
import { useCan } from '@/lib/auth'

export function MailboxCallback() {
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const ran = useRef(false)
  useEffect(() => {
    if (ran.current) return
    ran.current = true
    const code = sp.get('code'), state = sp.get('state')
    if (!code || !state) { toast.error(sp.get('error_description') ?? 'Connection cancelled'); nav('/mailboxes', { replace: true }); return }
    api.mailboxCallback(code, state).then(() => toast.success('Mailbox connected')).catch((e: Error) => toast.error(e.message, { duration: 20000 })).finally(() => nav('/mailboxes', { replace: true }))
  }, [sp, nav])
  return <p className="text-sm text-muted-foreground">Connecting your mailbox…</p>
}

function SendSwitch({ m }: { m: Mailbox }) {
  const qc = useQueryClient()
  const set = useMutation({ mutationFn: (v: boolean) => api.setMailbox(m.id, { send_enabled: v }), onSuccess: () => qc.invalidateQueries({ queryKey: ['mailboxes'] }), onError: (e: Error) => toast.error(e.message) })
  return <label className="flex items-center gap-2 text-sm"><Checkbox checked={m.send_enabled} disabled={!m.mine || m.status !== 'connected'} onCheckedChange={(v) => set.mutate(!!v)} />Allow TAG to send from this mailbox</label>
}

export default function Mailboxes() {
  const qc = useQueryClient()
  const can = useCan()
  const { data } = useQuery({ queryKey: ['mailboxes'], queryFn: api.mailboxes })
  const prov = useQuery({ queryKey: ['mailbox-providers'], queryFn: api.mailboxProviders })
  const connect = useMutation({ mutationFn: api.connectMailbox, onSuccess: (r) => { window.location.href = r.url }, onError: (e: Error) => toast.error(e.message) })
  const drop = useMutation({ mutationFn: api.disconnectMailbox, onSuccess: () => qc.invalidateQueries({ queryKey: ['mailboxes'] }) })
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">Mailboxes</h1>
      <p className="text-sm text-muted-foreground">Connect the mailbox TAG should use for you. Only you can change how your mailbox is used; a Manager can see that it is connected and disconnect it.</p>
      <div className="flex gap-2">
        <Button disabled={!prov.data?.google || !prov.data.key_set} onClick={() => connect.mutate('google')}>Connect Gmail</Button>
        <Button variant="outline" disabled={!prov.data?.microsoft || !prov.data.key_set} onClick={() => connect.mutate('microsoft')}>Connect Microsoft 365</Button>
      </div>
      {prov.data && (!prov.data.key_set || !(prov.data.google || prov.data.microsoft)) && (
        <p className="text-sm text-amber-700">
          {!prov.data.key_set ? 'The server has no MAILBOX_TOKEN_KEY. ' : ''}{!prov.data.google && !prov.data.microsoft ? 'No provider is configured: ' : 'Providers without keys stay disabled: '}
          set GOOGLE_CLIENT_ID/SECRET and/or MICROSOFT_CLIENT_ID/SECRET in backend/.env and restart (see the README, Mailboxes).
        </p>
      )}
      {data?.map((m) => (
        <Card key={m.id} className="space-y-2 p-4">
          <div className="flex justify-between text-sm"><span className="font-medium">{m.address} <span className="text-muted-foreground">({m.provider}{m.mine ? '' : ', not yours'})</span></span><span>{m.status}</span></div>
          <SendSwitch m={m} />
          {m.status !== 'revoked' && (m.mine || can('org.manage')) && <Button size="sm" variant="outline" onClick={() => drop.mutate(m.id)}>Disconnect</Button>}
        </Card>
      ))}
    </div>
  )
}
