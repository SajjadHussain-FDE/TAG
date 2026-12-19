import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, History, UserPlus } from 'lucide-react'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, PAGE_SIZE, ROLES, type Member, type Role } from '@/lib/api'
import { useAuth } from '@/lib/auth'

const roleLabel = (r: Role) => ROLES.find((x) => x.value === r)?.label ?? r
const tone = { active: 'bg-green-100 text-green-700', invited: 'bg-amber-100 text-amber-700', deactivated: 'bg-slate-200 text-slate-600' } as const
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : '—')

export default function Team() {
  const qc = useQueryClient()
  const { me } = useAuth()
  const [skip, setSkip] = useState(0)
  const [inviting, setInviting] = useState(false)
  const [viewing, setViewing] = useState<Member | null>(null)
  const { data, isLoading, error } = useQuery({
    queryKey: ['team', skip], queryFn: () => api.members({ limit: PAGE_SIZE, skip }), placeholderData: keepPreviousData,
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['team'] })
  const onError = (e: Error) => toast.error(e.message)

  const setRole = useMutation({ mutationFn: (v: { id: string; role: Role }) => api.setRole(v.id, v.role), onSuccess: refresh, onError })
  const deactivate = useMutation({ mutationFn: api.deactivate, onSuccess: refresh, onError })
  const reactivate = useMutation({ mutationFn: api.reactivate, onSuccess: refresh, onError })
  const remove = useMutation({ mutationFn: api.removeMember, onSuccess: refresh, onError })

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-1 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Team</h1>
        <Button variant="outline" onClick={() => setInviting(true)}><UserPlus /> Invite member</Button>
      </div>
      <p className="mb-4 text-sm text-muted-foreground">People in {me?.tenant.name}. You can only see and manage your own company's team.</p>

      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Member</TableHead><TableHead>Role</TableHead><TableHead>Status</TableHead>
              <TableHead>Last sign-in</TableHead><TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="text-muted-foreground">Loading…</TableCell></TableRow>}
            {error && <TableRow><TableCell colSpan={5} className="text-red-600">{(error as Error).message}</TableCell></TableRow>}
            {data?.items.map((m) => (
              <TableRow key={m.id}>
                <TableCell className="font-medium">{m.name}<div className="text-xs font-normal text-muted-foreground">{m.email}{m.user_id === me?.user.id && ' (you)'}</div></TableCell>
                <TableCell>
                  <Select value={m.role} onValueChange={(v) => v && setRole.mutate({ id: m.id, role: v as Role })}>
                    <SelectTrigger className="w-40" aria-label={`Role for ${m.email}`}><SelectValue>{roleLabel(m.role)}</SelectValue></SelectTrigger>
                    <SelectContent>{ROLES.map((r) => <SelectItem key={r.value} value={r.value}>{r.label}</SelectItem>)}</SelectContent>
                  </Select>
                </TableCell>
                <TableCell>
                  <Badge variant="secondary" className={`capitalize ${tone[m.status]}`}>{m.status}</Badge>
                  {m.status === 'invited' && <div className="text-xs text-muted-foreground">expires {when(m.invite_expires_at)}</div>}
                </TableCell>
                <TableCell>{when(m.last_login_at)}</TableCell>
                <TableCell className="text-right">
                  <div className="flex justify-end gap-1">
                    {m.status !== 'invited' && <Button variant="ghost" size="sm" onClick={() => setViewing(m)}><History /> Activity</Button>}
                    {m.status === 'active' && <Button variant="ghost" size="sm" onClick={() => deactivate.mutate(m.id)}>Deactivate</Button>}
                    {m.status === 'deactivated' && <Button variant="ghost" size="sm" onClick={() => reactivate.mutate(m.id)}>Reactivate</Button>}
                    <Button variant="ghost" size="sm" className="text-red-600" onClick={() => {
                      if (confirm(`Remove ${m.email} from ${me?.tenant.name}?`)) remove.mutate(m.id)
                    }}>{m.status === 'invited' ? 'Revoke' : 'Remove'}</Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && <Pager total={data.total} skip={skip} limit={PAGE_SIZE} onSkip={setSkip} />}
      </Card>

      <InviteDialog open={inviting} onOpenChange={setInviting} onDone={refresh} />
      <ActivityDialog member={viewing} onClose={() => setViewing(null)} />
    </div>
  )
}

function InviteDialog({ open, onOpenChange, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const [f, setF] = useState<{ email: string; name: string; role: Role }>({ email: '', name: '', role: 'recruiter' })
  const [link, setLink] = useState('')
  const invite = useMutation({
    mutationFn: () => api.invite(f),
    onSuccess: (m) => { setLink(`${location.origin}/accept-invite?token=${m.invite_token}`); onDone() },
    onError: (e: Error) => toast.error(e.message),
  })
  const close = (o: boolean) => {
    onOpenChange(o)
    if (!o) { setLink(''); setF({ email: '', name: '', role: 'recruiter' }) }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Invite member</DialogTitle>
          <DialogDescription>Email delivery is simulated in this version, so you share the invite link yourself.</DialogDescription>
        </DialogHeader>
        {link ? (
          <div className="grid gap-2">
            <Label htmlFor="link">Invite link (shown once, valid 7 days)</Label>
            <div className="flex gap-2">
              <Input id="link" readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
              <Button variant="outline" size="icon" aria-label="Copy invite link" onClick={() => navigator.clipboard.writeText(link).then(() => toast.success('Copied'))}><Copy /></Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-3">
            <div className="grid gap-1.5"><Label htmlFor="iemail">Email</Label><Input id="iemail" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
            <div className="grid gap-1.5"><Label htmlFor="iname">Name</Label><Input id="iname" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
            <div className="grid gap-1.5">
              <Label>Role</Label>
              <Select value={f.role} onValueChange={(v) => v && setF({ ...f, role: v as Role })}>
                <SelectTrigger className="w-full"><SelectValue>{roleLabel(f.role)}</SelectValue></SelectTrigger>
                <SelectContent>{ROLES.map((r) => <SelectItem key={r.value} value={r.value}>{r.label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          </div>
        )}
        <DialogFooter>
          {link ? <Button onClick={() => close(false)}>Done</Button>
            : <Button disabled={!f.email.includes('@') || invite.isPending} onClick={() => invite.mutate()}>Create invite</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function ActivityDialog({ member, onClose }: { member: Member | null; onClose: () => void }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['team', 'activity', member?.id], enabled: !!member, queryFn: () => api.memberActivity(member!.id, { limit: 50 }),
  })
  return (
    <Dialog open={!!member} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[80vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{member?.name ?? member?.email}'s activity</DialogTitle>
          <DialogDescription>Last sign-in: {when(data?.last_login_at ?? member?.last_login_at ?? null)}</DialogDescription>
        </DialogHeader>
        {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}
        {data && (
          <div className="grid gap-4 text-sm">
            <section>
              <h3 className="mb-1 font-medium">Candidate work ({data.activities.total})</h3>
              {data.activities.items.length === 0 && <p className="text-muted-foreground">Nothing yet.</p>}
              {data.activities.items.map((a) => (
                <div key={a.id} className="flex gap-3 border-b py-1.5 last:border-0"><span className="w-40 shrink-0 text-xs text-muted-foreground">{when(a.created_at)}</span><span>{a.text}</span></div>
              ))}
            </section>
            <section>
              <h3 className="mb-1 font-medium">Account events ({data.audit.total})</h3>
              {data.audit.items.length === 0 && <p className="text-muted-foreground">Nothing yet.</p>}
              {data.audit.items.map((a) => (
                <div key={a.id} className="flex gap-3 border-b py-1.5 last:border-0"><span className="w-40 shrink-0 text-xs text-muted-foreground">{when(a.at)}</span><span>{a.action}</span></div>
              ))}
            </section>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
