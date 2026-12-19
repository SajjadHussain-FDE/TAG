import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'

export function Pager({ total, skip, limit, onSkip }: { total: number; skip: number; limit: number; onSkip: (skip: number) => void }) {
  if (total <= limit && skip === 0) return null
  return (
    <div className="flex items-center justify-end gap-2 border-t px-4 py-2 text-sm text-muted-foreground">
      <span className="mr-2">{total === 0 ? 0 : skip + 1}–{Math.min(skip + limit, total)} of {total}</span>
      <Button variant="outline" size="icon" aria-label="Previous page" disabled={skip === 0} onClick={() => onSkip(Math.max(0, skip - limit))}><ChevronLeft /></Button>
      <Button variant="outline" size="icon" aria-label="Next page" disabled={skip + limit >= total} onClick={() => onSkip(skip + limit)}><ChevronRight /></Button>
    </div>
  )
}
