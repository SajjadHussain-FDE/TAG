import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { api } from '@/lib/api'

export default function Clients() {
  const qc = useQueryClient()
  const clients = useQuery({ queryKey: ['clients'], queryFn: api.clients }).data ?? []
  const [form, setForm] = useState({ name: '', industry: '' })
  const [contact, setContact] = useState<Record<string, { name: string; email: string }>>({})
  const refresh = () => qc.invalidateQueries({ queryKey: ['clients'] })
  const onError = (e: Error) => toast.error(e.message)
  const create = useMutation({ mutationFn: () => api.createClient(form), onSuccess: () => { setForm({ name: '', industry: '' }); refresh() }, onError })
  const addContact = useMutation({
    mutationFn: (id: string) => api.addContact(id, contact[id]),
    onSuccess: (_, id) => { setContact({ ...contact, [id]: { name: '', email: '' } }); refresh() }, onError,
  })
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <h1 className="text-xl font-semibold">Clients</h1>
      <p className="text-sm text-muted-foreground">The companies you recruit for. Contacts are the people at the client who review candidates.</p>
      <Card className="flex gap-2 p-4">
        <Input placeholder="Client name" aria-label="Client name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <Input placeholder="Industry (optional)" aria-label="Industry" value={form.industry} onChange={(e) => setForm({ ...form, industry: e.target.value })} />
        <Button variant="outline" disabled={!form.name.trim() || create.isPending} onClick={() => create.mutate()}><Plus /> Add client</Button>
      </Card>
      {clients.length === 0 && <p className="text-sm text-muted-foreground">No clients yet.</p>}
      {clients.map((c) => {
        const f = contact[c.id] ?? { name: '', email: '' }
        return (
          <Card key={c.id} className="space-y-2 p-4 text-sm">
            <div className="flex items-center gap-2">
              <span className="font-medium">{c.name}</span>
              {c.industry && <span className="text-muted-foreground">{c.industry}</span>}
              <Badge variant="secondary" className="ml-auto">{c.jobs} job{c.jobs === 1 ? '' : 's'}</Badge>
            </div>
            <div className="flex flex-wrap gap-1">
              {c.contacts.length === 0 && <span className="text-muted-foreground">No contacts yet.</span>}
              {c.contacts.map((h) => <Badge key={h.id} variant="outline">{h.name} · {h.email}</Badge>)}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (f.name.trim() && f.email.trim()) addContact.mutate(c.id) }}>
              <Input placeholder="Contact name" aria-label={`Contact name for ${c.name}`} value={f.name} onChange={(e) => setContact({ ...contact, [c.id]: { ...f, name: e.target.value } })} />
              <Input placeholder="Contact email" aria-label={`Contact email for ${c.name}`} value={f.email} onChange={(e) => setContact({ ...contact, [c.id]: { ...f, email: e.target.value } })} />
              <Button type="submit" variant="outline">Add contact</Button>
            </form>
          </Card>
        )
      })}
    </div>
  )
}
