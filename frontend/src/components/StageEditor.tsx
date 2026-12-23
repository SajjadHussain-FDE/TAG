import { useState } from 'react'
import { ArrowDown, ArrowUp, ChevronRight, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { STAGE_ACTIONS } from '@/lib/labels'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { Stage, StageKind } from '@/lib/api'

const KINDS: { v: StageKind; l: string }[] = [{ v: 'active', l: 'In progress' }, { v: 'won', l: 'Joined' }, { v: 'lost', l: 'Rejected' }]
const KIND_DOT: Record<StageKind, string> = { active: 'bg-sky-500', won: 'bg-green-600', lost: 'bg-red-500' }
export const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')

/** The steps of a hiring flow as an editable list with a live left-to-right preview. Keys are fixed once saved. `onSave` rejects with the server's reason. */
export function StageEditor({ saved, onSave, saving }: { saved: Stage[]; onSave: (rows: Stage[]) => void; saving: boolean }) {
  const [draft, setDraft] = useState<Stage[] | null>(null)
  const rows = draft ?? saved
  const isSaved = (k: string) => saved.some((s) => s.key === k)
  const edit = (i: number, patch: Partial<Stage>) => setDraft(rows.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const [open, setOpen] = useState<number | null>(null)
  const move = (i: number, d: -1 | 1) => { const r = [...rows]; [r[i], r[i + d]] = [r[i + d], r[i]]; setDraft(r); setOpen(null) }
  const remove = (i: number) => { // also drop it from other steps' "next" lists, which the server would reject
    const k = rows[i].key
    setDraft(rows.filter((_, j) => j !== i).map((s) => (s.next?.includes(k) ? { ...s, next: s.next.filter((x) => x !== k) } : s)))
    setOpen(null)
  }
  const toggle = (list: string[] | undefined, v: string) => (list?.includes(v) ? list.filter((x) => x !== v) : [...(list ?? []), v])
  return (
    <div className="space-y-3">
      <ol className="flex flex-wrap items-center gap-1 text-sm" aria-label="Flow preview">
        {rows.filter((s) => s.label.trim()).map((s, i) => (
          <li key={i} className="flex items-center gap-1">
            {i > 0 && <ChevronRight className="size-3.5 text-muted-foreground" />}
            <span className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5"><span className={`size-2 rounded-full ${KIND_DOT[s.kind]}`} />{s.label}</span>
          </li>
        ))}
      </ol>
      <div className="space-y-2">
        {rows.map((s, i) => (
          <div key={i} className="space-y-2">{/* index key: s.key changes while a new step is being named, which would remount the input and drop focus */}
          <div className="flex items-center gap-2">
            <span className="w-5 text-right text-xs text-muted-foreground">{i + 1}</span>
            <Input className="max-w-64" aria-label={`Step ${i + 1} name`} placeholder="Step name" value={s.label} onChange={(e) => edit(i, { label: e.target.value, ...(isSaved(s.key) ? {} : { key: slug(e.target.value) }) })} />
            <Select value={s.kind} onValueChange={(v) => v && edit(i, { kind: v as StageKind })}>
              <SelectTrigger className="w-36" aria-label={`Step ${i + 1} type`}><SelectValue>{KINDS.find((k) => k.v === s.kind)?.l}</SelectValue></SelectTrigger>
              <SelectContent>{KINDS.map((k) => <SelectItem key={k.v} value={k.v}>{k.l}</SelectItem>)}</SelectContent>
            </Select>
            <Button variant="ghost" size="icon" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up"><ArrowUp /></Button>
            <Button variant="ghost" size="icon" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="Move down"><ArrowDown /></Button>
            <Button variant="ghost" size="icon" aria-label="Remove step" onClick={() => remove(i)}><X /></Button>
            {s.kind === 'active' && (
              <Button variant={open === i ? 'secondary' : 'ghost'} size="sm" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>
                AI instructions{(s.goal || s.exit) && ' •'}
              </Button>
            )}
          </div>
          {open === i && s.kind === 'active' && (
            <div className="ml-7 grid gap-3 rounded-md border bg-muted/30 p-3 text-sm md:grid-cols-2">
              <label className="space-y-1"><span className="font-medium">Goal</span>
                <Textarea rows={2} maxLength={300} placeholder="What should the AI achieve in this step?" value={s.goal ?? ''} onChange={(e) => edit(i, { goal: e.target.value })} /></label>
              <label className="space-y-1"><span className="font-medium">Done when</span>
                <Textarea rows={2} maxLength={300} placeholder="e.g. Notice period, expected pay and location are known" value={s.exit ?? ''} onChange={(e) => edit(i, { exit: e.target.value })} /></label>
              <fieldset className="space-y-1"><legend className="font-medium">AI may <span className="font-normal text-muted-foreground">(none ticked = anything)</span></legend>
                {STAGE_ACTIONS.map((a) => (
                  <label key={a.v} className="flex items-center gap-2"><input type="checkbox" checked={!!s.actions?.includes(a.v)} onChange={() => edit(i, { actions: toggle(s.actions, a.v) })} />{a.l}</label>
                ))}</fieldset>
              <fieldset className="space-y-1"><legend className="font-medium">Can move to <span className="font-normal text-muted-foreground">(none ticked = the next step)</span></legend>
                {rows.filter((o, j) => j !== i && o.key && o.kind !== 'lost').map((o) => (
                  <label key={o.key} className="flex items-center gap-2"><input type="checkbox" checked={!!s.next?.includes(o.key)} onChange={() => edit(i, { next: toggle(s.next, o.key) })} />{o.label || o.key}</label>
                ))}
                <p className="text-xs text-muted-foreground">Rejected steps are always allowed.</p></fieldset>
            </div>
          )}
          </div>
        ))}
      </div>
      <div className="flex gap-2">
        <Button variant="outline" onClick={() => setDraft([...rows, { key: '', label: '', kind: 'active' }])}><Plus /> Add step</Button>
        <Button disabled={!draft || saving || rows.some((s) => !s.key || !s.label.trim())} onClick={() => onSave(rows)}>Save flow</Button>
        {draft && <Button variant="ghost" onClick={() => setDraft(null)}>Discard changes</Button>}
      </div>
      <p className="text-xs text-muted-foreground">New candidates start at step 1. A flow needs at least one Joined and one Rejected step. People can move candidates to any step; the AI follows each step's instructions and only proposes the moves allowed from it.</p>
    </div>
  )
}
