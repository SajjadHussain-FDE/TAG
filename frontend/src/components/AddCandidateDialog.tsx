import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api } from '@/lib/api'

export function AddCandidateDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient()
  const hms = useQuery({ queryKey: ['hms'], queryFn: api.hiringManagers })
  const [f, setF] = useState({ name: '', email: '', role: '', hm: '' })

  const create = useMutation({
    mutationFn: () => api.createCandidate({ name: f.name, email: f.email, role: f.role, hiring_manager_id: f.hm || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['candidates'] })
      setF({ name: '', email: '', role: '', hm: '' })
      onOpenChange(false)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const valid = f.name.trim() && f.email.trim() && f.role.trim()

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Add candidate</DialogTitle></DialogHeader>
        <div className="grid gap-3">
          {(['name', 'email', 'role'] as const).map((k) => (
            <div key={k} className="grid gap-1.5">
              <Label htmlFor={k} className="capitalize">{k}</Label>
              <Input id={k} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
            </div>
          ))}
          <div className="grid gap-1.5">
            <Label>Hiring manager</Label>
            <Select value={f.hm} onValueChange={(v) => setF({ ...f, hm: v ?? '' })}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Select…">{hms.data?.find((h) => h.id === f.hm)?.name}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {hms.data?.map((h) => <SelectItem key={h.id} value={h.id}>{h.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
        </div>
        <DialogFooter>
          <Button disabled={!valid || create.isPending} onClick={() => create.mutate()}>Add</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
