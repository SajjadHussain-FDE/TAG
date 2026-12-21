import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { MessageList } from '@/components/MessageList'
import { Pager } from '@/components/Pager'
import { api, PAGE_SIZE } from '@/lib/api'

export default function Outbox() {
  const [skip, setSkip] = useState(0)
  const { data, isLoading } = useQuery({
    queryKey: ['messages', skip], queryFn: () => api.messages({ limit: PAGE_SIZE, skip }), placeholderData: keepPreviousData,
  })
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="mb-1 text-xl font-semibold">Outbox</h1>
      <p className="mb-4 text-sm text-muted-foreground">Every email sent from a connected mailbox, and every reply TAG matched to a candidate.</p>
      {isLoading ? <p className="text-sm text-muted-foreground">Loading…</p> : <MessageList messages={data?.items ?? []} showCandidate />}
      {data && <Pager total={data.total} skip={skip} limit={PAGE_SIZE} onSkip={setSkip} />}
    </div>
  )
}
