import { Badge } from '@/components/ui/badge'
import type { Message } from '@/lib/api'

const label = { out: 'To candidate', in: 'From candidate', internal: 'Internal' } as const
const tone = { out: 'bg-sky-100 text-sky-700', in: 'bg-green-100 text-green-700', internal: 'bg-slate-100 text-slate-700' } as const

export function MessageList({ messages, showCandidate }: { messages: Message[]; showCandidate?: boolean }) {
  if (messages.length === 0) return <p className="text-sm text-muted-foreground">No messages yet.</p>
  return (
    <div className="flex flex-col gap-3">
      {messages.map((m) => (
        <div key={m.id} className="rounded-lg border bg-background p-3 text-sm">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <Badge variant="secondary" className={tone[m.direction]}>{label[m.direction]}</Badge>
            {showCandidate && <span className="font-medium">{m.candidate_name}</span>}
            <span className="text-muted-foreground">{m.to_addr}</span>
            <span className="ml-auto text-xs text-muted-foreground">{new Date(m.created_at).toLocaleString()}</span>
          </div>
          <div className="font-medium">{m.subject}</div>
          <div className="mt-1 whitespace-pre-wrap text-muted-foreground">{m.body}</div>
        </div>
      ))}
    </div>
  )
}
