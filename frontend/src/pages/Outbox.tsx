import { useQuery } from '@tanstack/react-query'
import { MessageList } from '@/components/MessageList'
import { api } from '@/lib/api'

export default function Outbox() {
  const { data, isLoading } = useQuery({ queryKey: ['messages'], queryFn: api.messages })
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="mb-1 text-xl font-semibold">Outbox</h1>
      <p className="mb-4 text-sm text-muted-foreground">Emails are simulated in v0.5 — everything the agent "sends" lands here.</p>
      {isLoading ? <p className="text-sm text-muted-foreground">Loading…</p> : <MessageList messages={data ?? []} showCandidate />}
    </div>
  )
}
