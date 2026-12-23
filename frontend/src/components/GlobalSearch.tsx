import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Search } from 'lucide-react'
import { StatusBadge } from '@/components/StatusBadge'
import { api } from '@/lib/api'

/** Find any candidate by name from anywhere (Ctrl/Cmd+K); picking one opens their page. */
export function GlobalSearch() {
  const nav = useNavigate()
  const input = useRef<HTMLInputElement>(null)
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [open, setOpen] = useState(false)
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 250); return () => clearTimeout(t) }, [q])
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); input.current?.focus() } }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [])
  const { data, isFetching } = useQuery({ queryKey: ['search', term], queryFn: () => api.candidates({ q: term, limit: 6, skip: 0 }), enabled: term.length > 1 })
  const rows = data?.items ?? []
  const go = (id: string) => { setQ(''); setTerm(''); setOpen(false); input.current?.blur(); nav(`/candidates/${id}`) }
  return (
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
        onKeyDown={(e) => { if (e.key === 'Escape') { setQ(''); input.current?.blur() } if (e.key === 'Enter' && rows[0]) go(rows[0].id) }}
        placeholder="Search candidates…" aria-label="Search candidates"
        className="h-10 w-full rounded-xl border bg-background pr-16 pl-9 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-3 focus-visible:ring-ring/40" />
      <kbd className="pointer-events-none absolute top-1/2 right-3 hidden -translate-y-1/2 rounded border px-1.5 text-xs text-muted-foreground sm:block">Ctrl K</kbd>
      {open && term.length > 1 && (
        <div className="absolute top-12 z-50 w-full rounded-xl border bg-popover p-1 shadow-lg" role="listbox">
          {rows.map((c) => (
            <button key={c.id} role="option" aria-selected={false} onMouseDown={(e) => { e.preventDefault(); go(c.id) }}
              className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-muted">
              <span className="min-w-0 flex-1"><span className="font-medium">{c.name}</span><span className="block truncate text-xs text-muted-foreground">{c.role}{c.client_name ? ` · ${c.client_name}` : ''}</span></span>
              <StatusBadge status={c.status} />
            </button>
          ))}
          {!rows.length && <p className="px-3 py-2 text-sm text-muted-foreground">{isFetching ? 'Searching…' : 'No candidates found.'}</p>}
        </div>
      )}
    </div>
  )
}
