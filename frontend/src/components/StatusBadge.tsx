import { Badge } from '@/components/ui/badge'
import type { Status } from '@/lib/api'

const color: Record<Status, string> = {
  applied: 'bg-slate-100 text-slate-700',
  screening: 'bg-sky-100 text-sky-700',
  interview: 'bg-violet-100 text-violet-700',
  offer: 'bg-amber-100 text-amber-800',
  onboarding: 'bg-teal-100 text-teal-700',
  hired: 'bg-green-100 text-green-700',
  rejected: 'bg-red-100 text-red-700',
}

export function StatusBadge({ status }: { status: Status }) {
  return <Badge variant="secondary" className={`capitalize ${color[status]}`}>{status}</Badge>
}
