import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Plus } from 'lucide-react'
import { toast } from 'sonner'
import { Pager } from '@/components/Pager'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { papi, when, type Company } from './api'

const SIZE = 25
const tone = { active: 'bg-green-100 text-green-700', suspended: 'bg-red-100 text-red-700', invited: 'bg-amber-100 text-amber-700', deactivated: 'bg-slate-200 text-slate-600' } as const

export default function Companies() {
  const qc = useQueryClient()
  const [skip, setSkip] = useState(0)
  const [creating, setCreating] = useState(false)
  const [viewing, setViewing] = useState<string | null>(null)
  const [changing, setChanging] = useState<Company | null>(null)
  const { data, isLoading, error } = useQuery({ queryKey: ['companies', skip], queryFn: () => papi.companies({ limit: SIZE, skip }), placeholderData: keepPreviousData })
  const refresh = () => qc.invalidateQueries({ queryKey: ['companies'] })

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-1 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Companies</h1>
        <Button onClick={() => setCreating(true)}><Plus /> New company</Button>
      </div>
      <p className="mb-4 text-sm text-muted-foreground">Onboard a company by creating it with its first admin. That admin then invites their own team. You see counts only, never their candidates or messages.</p>
      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Company</TableHead><TableHead>Status</TableHead><TableHead>Members</TableHead><TableHead>Candidates</TableHead>
              <TableHead>Created</TableHead><TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={6} className="text-muted-foreground">Loading…</TableCell></TableRow>}
            {error && <TableRow><TableCell colSpan={6} className="text-red-600">{(error as Error).message}</TableCell></TableRow>}
            {data?.items.length === 0 && <TableRow><TableCell colSpan={6} className="text-muted-foreground">No companies yet.</TableCell></TableRow>}
            {data?.items.map((c) => (
              <TableRow key={c.id}>
                <TableCell className="font-medium">{c.name}<div className="text-xs font-normal text-muted-foreground">{c.id}</div></TableCell>
                <TableCell><Badge variant="secondary" className={`capitalize ${tone[c.status]}`}>{c.status}</Badge></TableCell>
                <TableCell>{c.members_by_status.active} active{c.members_by_status.invited > 0 && <span className="text-muted-foreground">, {c.members_by_status.invited} invited</span>}</TableCell>
                <TableCell>{c.candidates}</TableCell>
                <TableCell>{when(c.created_at)}</TableCell>
                <TableCell className="text-right">
                  <div className="flex justify-end gap-1">
                    <Button variant="ghost" size="sm" onClick={() => setViewing(c.id)}>Details</Button>
                    <Button variant="ghost" size="sm" className={c.status === 'active' ? 'text-red-600' : ''} onClick={() => setChanging(c)}>
                      {c.status === 'active' ? 'Suspend' : 'Resume'}
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && <Pager total={data.total} skip={skip} limit={SIZE} onSkip={setSkip} />}
      </Card>
      <CreateDialog open={creating} onOpenChange={setCreating} onDone={refresh} />
      <DetailDialog id={viewing} onClose={() => setViewing(null)} />
      <StatusDialog company={changing} onClose={() => setChanging(null)} onDone={refresh} />
    </div>
  )
}

function InviteLink({ url, days }: { url: string; days: number }) {
  return (
    <div className="grid gap-2">
      <Label htmlFor="inv">Admin invite link (shown once, valid {days} days). Send it to the admin yourself.</Label>
      <div className="flex gap-2">
        <Input id="inv" readOnly value={url} onFocus={(e) => e.currentTarget.select()} />
        <Button variant="outline" size="icon" aria-label="Copy invite link" onClick={() => navigator.clipboard.writeText(url).then(() => toast.success('Copied'))}><Copy /></Button>
      </div>
    </div>
  )
}

function CreateDialog({ open, onOpenChange, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const empty = { name: '', admin_email: '', admin_name: '' }
  const [f, setF] = useState(empty)
  const [invite, setInvite] = useState<{ url: string; days: number } | null>(null)
  const create = useMutation({
    mutationFn: () => papi.createCompany(f),
    onSuccess: (r) => { setInvite({ url: r.invite_url, days: r.invite_days }); onDone() },
    onError: (e: Error) => toast.error(e.message),
  })
  const close = (o: boolean) => {
    onOpenChange(o)
    if (!o) { setInvite(null); setF(empty) }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New company</DialogTitle>
          <DialogDescription>Creates the company and invites its first Tenant Admin.</DialogDescription>
        </DialogHeader>
        {invite ? <InviteLink url={invite.url} days={invite.days} /> : (
          <div className="grid gap-3">
            <div className="grid gap-1.5"><Label htmlFor="cn">Company name</Label><Input id="cn" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
            <div className="grid gap-1.5"><Label htmlFor="ce">Admin email</Label><Input id="ce" type="email" value={f.admin_email} onChange={(e) => setF({ ...f, admin_email: e.target.value })} /></div>
            <div className="grid gap-1.5"><Label htmlFor="cm">Admin name (optional)</Label><Input id="cm" value={f.admin_name} onChange={(e) => setF({ ...f, admin_name: e.target.value })} /></div>
          </div>
        )}
        <DialogFooter>
          {invite ? <Button onClick={() => close(false)}>Done</Button>
            : <Button disabled={!f.name.trim() || !f.admin_email.includes('@') || create.isPending} onClick={() => create.mutate()}>Create company</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function DetailDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['company', id], enabled: !!id, queryFn: () => papi.company(id!) })
  const [invite, setInvite] = useState<{ url: string; days: number } | null>(null)
  const reissue = useMutation({
    mutationFn: (mid: string) => papi.reissue(id!, mid),
    onSuccess: (r) => { setInvite({ url: r.invite_url, days: r.invite_days }); void qc.invalidateQueries({ queryKey: ['company', id] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Dialog open={!!id} onOpenChange={(o) => { if (!o) { setInvite(null); onClose() } }}>
      <DialogContent className="max-h-[80vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{data?.name ?? 'Company'}</DialogTitle>
          <DialogDescription>{data ? `${data.id} · ${data.status} · ${data.candidates} candidates` : ' '}</DialogDescription>
        </DialogHeader>
        {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}
        {invite && <InviteLink url={invite.url} days={invite.days} />}
        {data && (
          <Table>
            <TableHeader><TableRow><TableHead>Member</TableHead><TableHead>Role</TableHead><TableHead>Status</TableHead><TableHead>Last sign-in</TableHead><TableHead /></TableRow></TableHeader>
            <TableBody>
              {data.members_list.map((m) => (
                <TableRow key={m.id}>
                  <TableCell>{m.name}<div className="text-xs text-muted-foreground">{m.email}</div></TableCell>
                  <TableCell>{m.role === 'tenant_admin' ? 'Tenant admin' : 'Recruiter'}</TableCell>
                  <TableCell><Badge variant="secondary" className={`capitalize ${tone[m.status]}`}>{m.status}</Badge></TableCell>
                  <TableCell>{when(m.last_login_at)}</TableCell>
                  <TableCell className="text-right">
                    {m.status === 'invited' && <Button variant="ghost" size="sm" disabled={reissue.isPending} onClick={() => reissue.mutate(m.id)}>New invite link</Button>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </DialogContent>
    </Dialog>
  )
}

function StatusDialog({ company, onClose, onDone }: { company: Company | null; onClose: () => void; onDone: () => void }) {
  const [code, setCode] = useState('')
  const action = company?.status === 'active' ? 'suspend' : 'resume'
  const change = useMutation({
    mutationFn: () => papi.setStatus(company!.id, action, code),
    onSuccess: () => { toast.success(action === 'suspend' ? 'Company suspended' : 'Company resumed'); onDone(); setCode(''); onClose() },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Dialog open={!!company} onOpenChange={(o) => { if (!o) { setCode(''); onClose() } }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{action === 'suspend' ? 'Suspend' : 'Resume'} {company?.name}?</DialogTitle>
          <DialogDescription>
            {action === 'suspend'
              ? 'Everyone in this company is signed out on their next request and cannot sign in. Their data is kept.'
              : 'Members can sign in again.'}{' '}
            Confirm with a new authenticator code (if you just used one, wait for the next).
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="su">Authenticator code</Label>
          <Input id="su" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant={action === 'suspend' ? 'destructive' : 'default'} disabled={code.length !== 6 || change.isPending} onClick={() => change.mutate()}>
            {action === 'suspend' ? 'Suspend company' : 'Resume company'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
