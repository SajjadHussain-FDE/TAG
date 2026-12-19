import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { api } from '@/lib/api'

const pad = (n: number) => String(n).padStart(2, '0')
const dayKey = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

export default function Calendar() {
  const [month, setMonth] = useState(() => new Date(new Date().getFullYear(), new Date().getMonth(), 1))
  const y = month.getFullYear()
  const m = month.getMonth()
  // Load just this month (wall-clock bounds: from inclusive, to exclusive); the server caps a page at 200.
  const from = dayKey(y, m, 1)
  const to = dayKey(m === 11 ? y + 1 : y, (m + 1) % 12, 1)
  const { data } = useQuery({
    queryKey: ['interviews', 'month', from], queryFn: () => api.interviews({ from, to, limit: 200 }), placeholderData: keepPreviousData,
  })
  const now = new Date()
  const today = dayKey(now.getFullYear(), now.getMonth(), now.getDate())
  const shift = (n: number) => setMonth(new Date(y, m + n, 1))

  // starts_at is wall-clock "YYYY-MM-DDTHH:MM", so the first 10 chars are the day (no timezone math).
  const byDay: Record<string, NonNullable<typeof data>['items']> = {}
  for (const i of data?.items ?? []) if (i.status !== 'cancelled') (byDay[i.starts_at.slice(0, 10)] ??= []).push(i)

  const cells = [
    ...Array<null>(month.getDay()).fill(null),
    ...Array.from({ length: new Date(y, m + 1, 0).getDate() }, (_, i) => i + 1),
  ]

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex items-center gap-2">
        <h1 className="mr-auto text-xl font-semibold">
          {month.toLocaleString(undefined, { month: 'long', year: 'numeric' })}
        </h1>
        <Button variant="outline" size="icon" aria-label="Previous month" onClick={() => shift(-1)}><ChevronLeft /></Button>
        <Button variant="outline" onClick={() => setMonth(new Date(now.getFullYear(), now.getMonth(), 1))}>Today</Button>
        <Button variant="outline" size="icon" aria-label="Next month" onClick={() => shift(1)}><ChevronRight /></Button>
      </div>
      {data && data.total > data.items.length && (
        <p className="mb-2 text-sm text-amber-700">Showing the first {data.items.length} of {data.total} interviews this month.</p>
      )}
      <Card className="gap-0 overflow-hidden p-0">
        <div className="grid grid-cols-7 border-b bg-muted/40 text-center text-xs font-medium text-muted-foreground">
          {WEEKDAYS.map((d) => <div key={d} className="py-2">{d}</div>)}
        </div>
        <div className="grid grid-cols-7">
          {cells.map((d, idx) => {
            const k = d && dayKey(y, m, d)
            return (
              <div key={idx} className="min-h-24 border-r border-b p-1.5 text-xs [&:nth-child(7n)]:border-r-0">
                {d && (
                  <>
                    <div className={`mb-1 inline-flex size-6 items-center justify-center rounded-full ${k === today ? 'bg-primary text-primary-foreground' : 'text-muted-foreground'}`}>{d}</div>
                    <div className="flex flex-col gap-1">
                      {byDay[k!]?.map((i) => (
                        <Link
                          key={i.id}
                          to={`/candidates/${i.candidate_id}`}
                          title={`${i.candidate_name} · ${i.interviewer ?? 'no interviewer'} · ${i.status}`}
                          className="truncate rounded bg-violet-100 px-1.5 py-0.5 text-violet-800 hover:bg-violet-200"
                        >
                          {i.starts_at.slice(11, 16)} {i.candidate_name}
                        </Link>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )
          })}
        </div>
      </Card>
    </div>
  )
}
