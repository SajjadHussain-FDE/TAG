import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api } from '@/lib/api'

const EMPTY = { job: '', name: '', email: '', phone: '', company: '', years: '', source: '' }

export function AddCandidateDialog({ open, onOpenChange, jobId }: { open: boolean; onOpenChange: (o: boolean) => void; jobId?: string }) {
  const qc = useQueryClient()
  const jobs = useQuery({ queryKey: ['jobs', 'open'], queryFn: () => api.jobs({ limit: 100 }) }).data?.items.filter((j) => j.status === 'open') ?? []
  const [f, setF] = useState({ ...EMPTY, job: jobId ?? '' })
  const [resume, setResume] = useState<File | null>(null)
  const set = (k: keyof typeof EMPTY, v: string) => setF({ ...f, [k]: v })

  const create = useMutation({
    mutationFn: async () => {
      const c = await api.createCandidate({
        job_id: f.job, name: f.name, email: f.email, phone: f.phone, current_company: f.company, source: f.source,
        experience_years: f.years ? Number(f.years) : null,
      })
      if (resume) await api.uploadResume(c.id, resume).catch((e: Error) => toast.error(`Candidate added, but the resume failed: ${e.message}`))
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['candidates'] })
      qc.invalidateQueries({ queryKey: ['pipeline'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      setF({ ...EMPTY, job: jobId ?? '' })
      setResume(null)
      onOpenChange(false)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const valid = f.job && f.name.trim() && f.email.trim()

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Add candidate</DialogTitle></DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label>Job (JD)</Label>
            <Select value={f.job} onValueChange={(v) => set('job', v ?? '')}>
              <SelectTrigger className="w-full" aria-label="Job"><SelectValue placeholder="Pick the JD this candidate is for…">{jobs.find((j) => j.id === f.job)?.title}</SelectValue></SelectTrigger>
              <SelectContent>{jobs.map((j) => <SelectItem key={j.id} value={j.id}>{j.title}{j.client_name ? ` · ${j.client_name}` : ''}</SelectItem>)}</SelectContent>
            </Select>
            {jobs.length === 0 && <p className="text-xs text-muted-foreground">No open JDs are shared with you yet. Ask your manager to assign one.</p>}
          </div>
          <div className="grid grid-cols-2 gap-3">
            {([['name', 'Name'], ['email', 'Email'], ['phone', 'Phone'], ['company', 'Current company'], ['years', 'Experience (years)']] as const).map(([k, label]) => (
              <div key={k} className="grid gap-1.5">
                <Label htmlFor={k}>{label}</Label>
                <Input id={k} type={k === 'years' ? 'number' : 'text'} min={0} step="0.5" value={f[k]} onChange={(e) => set(k, e.target.value)} />
              </div>
            ))}
            <div className="grid gap-1.5">
              <Label htmlFor="source">Sourced from</Label>
              <Input id="source" list="sources" placeholder="Naukri, LinkedIn…" value={f.source} onChange={(e) => set('source', e.target.value)} />
              <datalist id="sources">{['Naukri', 'LinkedIn', 'Referral', 'Job board', 'Other'].map((s) => <option key={s} value={s} />)}</datalist>
            </div>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="resume">Resume (PDF, DOC, DOCX, TXT, RTF; max 10 MB)</Label>
            <Input id="resume" type="file" accept=".pdf,.doc,.docx,.txt,.rtf" onChange={(e) => setResume(e.target.files?.[0] ?? null)} />
          </div>
        </div>
        <DialogFooter>
          <Button disabled={!valid || create.isPending} onClick={() => create.mutate()}>{create.isPending ? 'Adding…' : 'Add'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
