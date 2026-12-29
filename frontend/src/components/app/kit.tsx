/** Small building blocks every product page shares. */
import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { cn } from 'cn'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useAuth } from '@/lib/auth'
import { getJd } from '@/services'

/** For <Link>s that look like buttons. */
export const buttonClass = (o?: Parameters<typeof buttonVariants>[0]) => cn(buttonVariants(o))

export const GREEN = 'bg-[#1a9662] text-white hover:bg-[#1a9662]/85'
export const AMBER = 'bg-[#e09522] text-white hover:bg-[#e09522]/85'
export const RED = 'bg-[#c53e45] text-white hover:bg-[#c53e45]/85'

export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** UI gating only; the server must enforce this once decisions are real. */
export function useRole() {
  const { me } = useAuth()
  const isManager = me?.role === 'manager' || me?.role === 'tenant_admin' // one role, two stored names
  return { name: me?.user.name || me?.user.email || 'You', isManager, canDecide: isManager, canExport: isManager, canClear: isManager }
}

export function PageHeader({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold text-sidebar">{title}</h1>
        {sub && <p className="mt-0.5 text-sm text-muted-foreground">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Panel({ title, actions, children, className = '' }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Card className={`gap-3 p-5 ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-sidebar">{title}</h2>
          {actions}
        </div>
      )}
      {children}
    </Card>
  )
}

export function Empty({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <Card className="items-center gap-3 p-8 text-center">
      <p className="text-sm text-muted-foreground">{text}</p>
      {children && <div className="flex flex-wrap justify-center gap-2">{children}</div>}
    </Card>
  )
}

interface QueryProps<T> {
  query: UseQueryResult<T>
  children: (data: T) => ReactNode
  isEmpty?: (data: T) => boolean
  empty?: ReactNode
}

/** Loading, error and empty states in one place. In development, add ?state=loading|empty|error to the URL to look at them. */
export function Query<T>({ query, children, isEmpty, empty }: QueryProps<T>) {
  const forced = useSearchParams()[0].get('state')
  const state = import.meta.env.DEV ? forced : null
  if (state === 'loading' || query.isPending) return <p role="status" className="py-10 text-center text-sm text-muted-foreground">Loading…</p>
  if (state === 'error' || query.isError) {
    return (
      <Card role="alert" className="items-center gap-3 p-8 text-center">
        <p className="text-sm text-destructive">{query.error?.message ?? 'Something went wrong.'}</p>
        <Button variant="outline" onClick={() => query.refetch()}>Try again</Button>
      </Card>
    )
  }
  if (state === 'empty' || isEmpty?.(query.data)) return <>{empty ?? <Empty text="Nothing here yet." />}</>
  return <>{children(query.data)}</>
}

const TONES = {
  green: 'bg-green-100 text-green-800', blue: 'bg-blue-100 text-blue-800', amber: 'bg-amber-100 text-amber-800',
  orange: 'bg-orange-100 text-orange-800', red: 'bg-red-100 text-red-800', grey: 'bg-slate-200 text-slate-700',
}
const STATUS_TONE: Record<string, keyof typeof TONES> = {
  Active: 'green', Parsed: 'green', Approved: 'green', Pass: 'green', Confirmed: 'green', Corrected: 'green', matched: 'green',
  Validated: 'blue', Pending: 'blue', 'Pending approval': 'blue', Low: 'blue', Uploaded: 'blue', Parsing: 'blue',
  Draft: 'amber', 'Duplicate review': 'amber', Partial: 'amber', partial: 'amber', Medium: 'amber', 'Changes requested': 'amber', Open: 'amber',
  'Key skills': 'amber', 'Resumes uploaded': 'blue', Ranked: 'blue', Formatted: 'green',
  'Good fit': 'green', 'Partial fit': 'orange', 'Not relevant': 'red',
  Failed: 'red', Fail: 'red', Rejected: 'red', High: 'red', missing: 'red',
}

export function Status({ value, label }: { value: string; label?: string }) {
  return <span className={`inline-block rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONES[STATUS_TONE[value] ?? 'grey']}`}>{label ?? value}</span>
}

export function Mock({ children = 'Mock' }: { children?: ReactNode }) {
  return <span className="inline-block rounded border border-dashed border-amber-500 px-1.5 text-[11px] font-medium text-amber-700">{children}</span>
}

export function Bar({ label, value, max = 100, text, color = '#2266be' }: { label: string; value: number; max?: number; text: string; color?: string }) {
  return (
    <div className="grid grid-cols-[9rem_1fr_3.5rem] items-center gap-3 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="h-3 overflow-hidden rounded bg-[#eef4fd]"><span className="block h-full rounded" style={{ width: `${(value / max) * 100}%`, background: color }} /></span>
      <span className="text-right font-semibold">{text}</span>
    </div>
  )
}

export function Choice({ label, value, onChange, options, all, className = '' }: {
  label: string; value: string; onChange: (v: string) => void; options: (string | { value: string; label: string })[]; all?: string; className?: string
}) {
  return (
    <label className={`grid content-start gap-1 text-xs font-medium text-muted-foreground ${className}`}>
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-8 rounded-lg border border-input bg-card px-2 text-sm font-normal text-foreground">
        {all !== undefined && <option value="">{all}</option>}
        {options.map((o) => {
          const v = typeof o === 'string' ? o : o.value
          return <option key={v} value={v}>{typeof o === 'string' ? o : o.label}</option>
        })}
      </select>
    </label>
  )
}

export function Confirm({ trigger, title, text, confirm = 'Confirm', onConfirm, disabled, className }: {
  trigger: ReactNode; title: string; text: string; confirm?: string; onConfirm: () => void; disabled?: boolean; className?: string
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button className={className} variant={className ? 'default' : 'outline'} disabled={disabled} onClick={() => setOpen(true)}>{trigger}</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{text}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button onClick={() => { setOpen(false); onConfirm() }}>{confirm}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

/** Who owns a job and who touched it last, so teammates don't work over each other unknowingly. */
export function JdPeople({ jdId }: { jdId: string }) {
  const { data: j } = useQuery({ queryKey: ['jd', jdId], queryFn: () => getJd(jdId) })
  if (!j || j.sample) return null
  return (
    <p className="mb-3 text-sm text-muted-foreground">
      Owner: <span className="font-medium text-foreground">{j.recruiter}</span>
      {j.lastWorked && <> · Last worked: <span className="font-medium text-foreground">{j.lastWorked.name}</span>, {when(j.lastWorked.at)}</>}
    </p>
  )
}

export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="font-medium text-primary hover:underline">{children}</Link>
}

export function downloadCsv(fileName: string, rows: (string | number)[][]) {
  // Leading =,+,-,@ would run as a formula when the file is opened in a spreadsheet.
  const cell = (v: string | number) => `"${String(v).replace(/^[=+\-@]/, "'$&").replace(/"/g, '""')}"`
  const url = URL.createObjectURL(new Blob([rows.map((r) => r.map(cell).join(',')).join('\n')], { type: 'text/csv' }))
  Object.assign(document.createElement('a'), { href: url, download: fileName }).click()
  URL.revokeObjectURL(url)
}
