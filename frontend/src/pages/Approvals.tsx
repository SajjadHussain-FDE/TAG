import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { api, fmtWhen, type AiAction } from '@/lib/api'
import { kindLabel } from '@/lib/labels'

const STATUSES = ['pending', 'executed', 'failed', 'rejected'] as const

function ActionCard({ a }: { a: AiAction }) {
  const qc = useQueryClient()
  const isEmail = a.payload.body !== undefined
  const [subject, setSubject] = useState(a.payload.subject ?? '')
  const [body, setBody] = useState(a.payload.body ?? '')
  const done = () => { qc.invalidateQueries({ queryKey: ['ai-actions'] }); qc.invalidateQueries({ queryKey: ['notifications'] }) }
  const approve = useMutation({
    mutationFn: () => api.approveAction(a.id, isEmail && (subject !== a.payload.subject || body !== a.payload.body) ? { subject, body } : undefined),
    onSuccess: (r) => { if (r.status === 'failed') toast.error(r.error ?? 'Failed'); else toast.success('Done'); done() }, onError: (e: Error) => toast.error(e.message),
  })
  const reject = useMutation({ mutationFn: () => api.rejectAction(a.id), onSuccess: done, onError: (e: Error) => toast.error(e.message) })
  return (
    <Card className="space-y-2 p-4">
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <div><span className="font-medium">{kindLabel(a.kind)}</span>{a.candidate_name && <> · <Link className="underline" to={`/candidates/${a.candidate_id}`}>{a.candidate_name}</Link></>}</div>
        <span className="text-muted-foreground">{a.source} · {fmtWhen(a.created_at)}</span>
      </div>
      {isEmail && a.payload.to && <div className="text-sm text-muted-foreground">To: {a.payload.to}</div>}
      {a.status === 'pending' && isEmail ? (
        <><Input value={subject} onChange={(e) => setSubject(e.target.value)} /><Textarea rows={6} value={body} onChange={(e) => setBody(e.target.value)} /></>
      ) : <div className="text-sm">{a.summary}{a.error && <div className="text-destructive">{a.error}</div>}</div>}
      {a.status === 'pending' ? (
        <div className="flex gap-2">
          <Button size="sm" onClick={() => approve.mutate()} disabled={approve.isPending}>Approve{isEmail ? ' & send' : ''}</Button>
          <Button size="sm" variant="outline" onClick={() => reject.mutate()} disabled={reject.isPending}>Reject</Button>
        </div>
      ) : <div className="text-xs text-muted-foreground">{a.status}</div>}
    </Card>
  )
}

export default function Approvals() {
  const qc = useQueryClient()
  const [status, setStatus] = useState<(typeof STATUSES)[number]>('pending')
  const { data } = useQuery({ queryKey: ['ai-actions', status], queryFn: () => api.aiActions(status, { limit: 50 }), refetchInterval: 15000 })
  const notes = useQuery({ queryKey: ['notifications'], queryFn: api.notifications, refetchInterval: 15000 })
  const read = useMutation({ mutationFn: api.readNotifications, onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">Approvals</h1>
      <p className="text-sm text-muted-foreground">The AI only proposes. Emails, interviews and stage moves run when you approve them (unless an admin allowed a templated email to run by itself).</p>
      {!!notes.data?.items.length && (
        <Card className="p-4 text-sm">
          <div className="mb-1 flex justify-between font-medium">Notifications ({notes.data.unread} new)<Button size="sm" variant="ghost" onClick={() => read.mutate()}>Mark read</Button></div>
          {notes.data.items.slice(0, 8).map((n) => <div key={n.id} className={n.read ? 'text-muted-foreground' : ''}>{n.text}</div>)}
        </Card>
      )}
      <div className="flex gap-2">{STATUSES.map((s) => <Button key={s} size="sm" variant={s === status ? 'default' : 'outline'} onClick={() => setStatus(s)}>{s}</Button>)}</div>
      {data?.items.map((a) => <ActionCard key={a.id} a={a} />)}
      {data && !data.items.length && <p className="text-sm text-muted-foreground">Nothing {status}.</p>}
    </div>
  )
}
