import { Badge } from '@/components/ui/badge'
import { useStages } from '@/lib/stages'

const color = { active: 'bg-sky-100 text-sky-700', won: 'bg-green-100 text-green-700', lost: 'bg-red-100 text-red-700' } as const

export function StatusBadge({ status }: { status: string }) {
  const { label, kind } = useStages()
  return <Badge variant="secondary" className={color[kind(status) ?? 'active']}>{label(status)}</Badge>
}
