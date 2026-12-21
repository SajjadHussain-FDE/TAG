import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { api, type EmailTemplate, type Mailbox } from '@/lib/api'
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

const Flag = ({ m, k, label }: { m: Mailbox; k: 'monitor_enabled' | 'send_enabled' | 'auto_send_allowed'; label: string }) => {
  const qc = useQueryClient()
  const set = useMutation({ mutationFn: (v: boolean) => api.setMailbox(m.id, { [k]: v }), onSuccess: () => qc.invalidateQueries({ queryKey: ['mailboxes'] }), onError: (e: Error) => toast.error(e.message) })
  return <label className="flex items-center gap-2 text-sm"><Checkbox checked={m[k]} disabled={!m.mine || m.status !== 'connected'} onCheckedChange={(v) => set.mutate(!!v)} />{label}</label>
}

function Automation() {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['ai-settings'], queryFn: api.aiSettings })
  const [hours, setHours] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: (b: Parameters<typeof api.putAiSettings>[0]) => api.putAiSettings(b),
    onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: ['ai-settings'] }) }, onError: (e: Error) => toast.error(e.message),
  })
  if (!data) return null
  return (
    <Card className="space-y-2 p-4">
      <h2 className="font-medium">Automation rules</h2>
      <p className="text-sm text-muted-foreground">Everything needs approval unless ticked here. Even then it only runs from a mailbox whose owner allowed auto-send, and only from a template.</p>
      {data.auto_allowed_kinds.map((k) => (
        <label key={k} className="flex items-center gap-2 text-sm">
          <Checkbox checked={data.auto.includes(k)} onCheckedChange={(v) => save.mutate({ auto: v ? [...data.auto, k] : data.auto.filter((x) => x !== k) })} />{k}
        </label>
      ))}
      <label className="flex items-center gap-2 text-sm">Chase unanswered outreach after
        <Input className="w-20" value={hours ?? String(data.followup_after_hours)} onChange={(e) => setHours(e.target.value)} />hours
        <Button size="sm" variant="outline" onClick={() => save.mutate({ followup_after_hours: Number(hours ?? data.followup_after_hours) })}>Save</Button>
      </label>
    </Card>
  )
}

function TemplateRow({ t }: { t: EmailTemplate }) {
  const qc = useQueryClient()
  const [subject, setSubject] = useState(t.subject)
  const [body, setBody] = useState(t.body)
  const save = useMutation({ mutationFn: () => api.putTemplate(t.key, { subject, body }), onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: ['templates'] }) }, onError: (e: Error) => toast.error(e.message) })
  return (
    <div className="space-y-1 border-t pt-2">
      <div className="text-sm font-medium">{t.key}{t.custom ? '' : ' (default)'}</div>
      <Input value={subject} onChange={(e) => setSubject(e.target.value)} />
      <Textarea rows={4} value={body} onChange={(e) => setBody(e.target.value)} />
      <Button size="sm" variant="outline" disabled={save.isPending || (subject === t.subject && body === t.body)} onClick={() => save.mutate()}>Save</Button>
    </div>
  )
}

function Templates() {
  const { data } = useQuery({ queryKey: ['templates'], queryFn: api.templates })
  return (
    <Card className="space-y-2 p-4">
      <h2 className="font-medium">Email templates</h2>
      <p className="text-sm text-muted-foreground">The only text rules may send without approval. Placeholders: {'{{name}} {{role}} {{note}} {{recruiter}} {{when}} {{email}}'}. Saving a template approves it.</p>
      {data?.map((t) => <TemplateRow key={t.key + t.subject + t.body} t={t} />)}
    </Card>
  )
}

export default function Mailboxes() {
  const qc = useQueryClient()
  const can = useCan()
  const { data } = useQuery({ queryKey: ['mailboxes'], queryFn: api.mailboxes })
  const prov = useQuery({ queryKey: ['mailbox-providers'], queryFn: api.mailboxProviders })
  const sync = useMutation({
    mutationFn: api.syncMailbox,
    onSuccess: (r) => { toast.success(r.stored ? `${r.stored} new message(s) matched to candidates` : 'Nothing new for your candidates'); qc.invalidateQueries({ queryKey: ['mailboxes'] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  const connect = useMutation({ mutationFn: api.connectMailbox, onSuccess: (r) => { window.location.href = r.url }, onError: (e: Error) => toast.error(e.message) })
  const drop = useMutation({ mutationFn: api.disconnectMailbox, onSuccess: () => qc.invalidateQueries({ queryKey: ['mailboxes'] }) })
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">Mailboxes</h1>
      <p className="text-sm text-muted-foreground">TAG only reads a mailbox its owner connected, only mail that arrives after connecting, and only keeps messages from your candidates. Emails go out from the owner's mailbox after the owner approves.</p>
      <div className="flex gap-2">
        <Button disabled={!prov.data?.google || !prov.data.key_set} onClick={() => connect.mutate('google')}>Connect Gmail</Button>
        <Button variant="outline" disabled={!prov.data?.microsoft || !prov.data.key_set} onClick={() => connect.mutate('microsoft')}>Connect Microsoft 365</Button>
      </div>
      {prov.data && (!prov.data.key_set || !(prov.data.google || prov.data.microsoft)) && (
        <p className="text-sm text-amber-700">
          {!prov.data.key_set ? 'The server has no MAILBOX_TOKEN_KEY. ' : ''}{!prov.data.google && !prov.data.microsoft ? 'No provider is configured: ' : 'Providers without keys stay disabled: '}
          set GOOGLE_CLIENT_ID/SECRET and/or MICROSOFT_CLIENT_ID/SECRET in backend/.env and restart (see the README, AI agent &gt; Mailboxes).
        </p>
      )}
      {data?.map((m) => (
        <Card key={m.id} className="space-y-2 p-4">
          <div className="flex justify-between text-sm"><span className="font-medium">{m.address} <span className="text-muted-foreground">({m.provider}{m.mine ? '' : ', not yours'})</span></span><span>{m.status}</span></div>
          {m.mine && <p className="text-sm text-muted-foreground">Reads only replies from the {m.watching ?? 0} candidate(s) you own. Nothing else in this mailbox is requested.</p>}
          <div className="flex flex-wrap gap-4">
            <Flag m={m} k="monitor_enabled" label="Watch for candidate replies" />
            <Flag m={m} k="send_enabled" label="Send approved emails" />
            <Flag m={m} k="auto_send_allowed" label="Allow rule-based auto-send" />
          </div>
          {m.mine && m.status === 'connected' && <Button size="sm" variant="outline" disabled={sync.isPending} onClick={() => sync.mutate(m.id)}>{sync.isPending ? 'Checking…' : 'Sync now'}</Button>}
          {m.status !== 'revoked' && (m.mine || can('org.manage')) && <Button size="sm" variant="outline" onClick={() => drop.mutate(m.id)}>Disconnect</Button>}
        </Card>
      ))}
      {can('automation.manage') && <Automation />}
      {can('templates.manage') && <Templates />}
    </div>
  )
}
