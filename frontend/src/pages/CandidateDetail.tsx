import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { toast } from 'sonner'
import { MessageList } from '@/components/MessageList'
import { StatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { api, fmtWhen, STATUSES, type Status } from '@/lib/api'

export default function CandidateDetail() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const { data: c, isLoading, error } = useQuery({ queryKey: ['candidate', id], queryFn: () => api.candidate(id) })
  const [reply, setReply] = useState('')
  const refresh = () => qc.invalidateQueries()
  const onError = (e: Error) => toast.error(e.message)

  const setStatus = useMutation({ mutationFn: (s: Status) => api.setStatus(id, s), onSuccess: refresh, onError })
  const setDoc = useMutation({ mutationFn: (v: { id: string; received: boolean }) => api.setDoc(v.id, v.received), onSuccess: refresh, onError })
  const setOb = useMutation({ mutationFn: (v: { id: string; done: boolean }) => api.setOnboarding(v.id, v.done), onSuccess: refresh, onError })
  const simulate = useMutation({
    mutationFn: () => api.candidateReply(id, reply),
    onSuccess: (r) => { setReply(''); toast.success(r.reply || 'Agent handled the reply'); refresh() },
    onError,
  })

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (error || !c) return <p className="text-sm text-red-600">{(error as Error)?.message ?? 'Not found'}</p>

  return (
    <div className="mx-auto max-w-5xl">
      <Link to="/" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Candidates</Link>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div>
          <h1 className="text-xl font-semibold">{c.name}</h1>
          <p className="text-sm text-muted-foreground">{c.role} · {c.email} · HM: {c.hiring_manager?.name ?? '—'}</p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <StatusBadge status={c.status} />
          <Select value={c.status} onValueChange={(v) => v && setStatus.mutate(v as Status)}>
            <SelectTrigger className="w-36 capitalize"><SelectValue /></SelectTrigger>
            <SelectContent>{STATUSES.map((s) => <SelectItem key={s} value={s} className="capitalize">{s}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      </div>

      <Tabs defaultValue="checklists">
        <TabsList>
          <TabsTrigger value="checklists">Checklists</TabsTrigger>
          <TabsTrigger value="interviews">Interviews</TabsTrigger>
          <TabsTrigger value="messages">Messages</TabsTrigger>
          <TabsTrigger value="activity">Activity</TabsTrigger>
        </TabsList>

        <TabsContent value="checklists" className="mt-4 grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Documents</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              {c.documents.length === 0 && <p className="text-sm text-muted-foreground">None requested.</p>}
              {c.documents.map((d) => (
                <label key={d.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={d.received} onCheckedChange={(v) => setDoc.mutate({ id: d.id, received: !!v })} />
                  <span className={d.received ? 'text-muted-foreground line-through' : ''}>{d.name}</span>
                  {!d.received && d.last_requested_at && <Badge variant="outline" className="ml-auto">chased {new Date(d.last_requested_at).toLocaleDateString()}</Badge>}
                </label>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Onboarding</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              {c.onboarding.length === 0 && <p className="text-sm text-muted-foreground">No onboarding items. Ask TAG to add some.</p>}
              {c.onboarding.map((o) => (
                <label key={o.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={o.done} onCheckedChange={(v) => setOb.mutate({ id: o.id, done: !!v })} />
                  <span className={o.done ? 'text-muted-foreground line-through' : ''}>{o.title}</span>
                </label>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="interviews" className="mt-4">
          <Card>
            <CardContent className="flex flex-col gap-2">
              {c.interviews.length === 0 && <p className="text-sm text-muted-foreground">No interviews. Ask TAG to schedule one.</p>}
              {c.interviews.map((i) => (
                <div key={i.id} className="flex items-center gap-3 text-sm">
                  <span className="font-medium">{fmtWhen(i.starts_at)}</span>
                  <span className="text-muted-foreground">{i.duration_min} min · {i.interviewer ?? 'no interviewer'}</span>
                  <Badge variant="secondary" className="ml-auto capitalize">{i.status}</Badge>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="messages" className="mt-4 grid gap-4">
          <Card>
            <CardHeader><CardTitle>Simulate candidate reply</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              <Textarea value={reply} onChange={(e) => setReply(e.target.value)} placeholder={`e.g. "Hi, can we do Thursday at 3pm instead?"`} />
              <Button className="self-end" disabled={!reply.trim() || simulate.isPending} onClick={() => simulate.mutate()}>
                {simulate.isPending ? 'TAG is working…' : 'Send as candidate'}
              </Button>
            </CardContent>
          </Card>
          <MessageList messages={[...c.messages].reverse()} />
        </TabsContent>

        <TabsContent value="activity" className="mt-4">
          <Card>
            <CardContent className="flex flex-col gap-2 text-sm">
              {c.activities.length === 0 && <p className="text-muted-foreground">No activity yet.</p>}
              {c.activities.map((a) => (
                <div key={a.id} className="flex gap-3">
                  <span className="w-40 shrink-0 text-xs text-muted-foreground">{new Date(a.created_at).toLocaleString()}</span>
                  <span>{a.text}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
