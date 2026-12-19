import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Pager } from '@/components/Pager'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, fmtWhen, PAGE_SIZE } from '@/lib/api'

export default function Interviews() {
  const [skip, setSkip] = useState(0)
  const { data, isLoading } = useQuery({
    queryKey: ['interviews', 'list', skip], queryFn: () => api.interviews({ limit: PAGE_SIZE, skip }), placeholderData: keepPreviousData,
  })
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="mb-4 text-xl font-semibold">Interviews</h1>
      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow><TableHead>When</TableHead><TableHead>Candidate</TableHead><TableHead>Interviewer</TableHead><TableHead>Duration</TableHead><TableHead>Status</TableHead></TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="text-muted-foreground">Loading…</TableCell></TableRow>}
            {data?.items.length === 0 && <TableRow><TableCell colSpan={5} className="text-muted-foreground">No interviews yet. Ask TAG to schedule one.</TableCell></TableRow>}
            {data?.items.map((i) => (
              <TableRow key={i.id}>
                <TableCell>{fmtWhen(i.starts_at)}</TableCell>
                <TableCell><Link className="underline-offset-2 hover:underline" to={`/candidates/${i.candidate_id}`}>{i.candidate_name}</Link></TableCell>
                <TableCell>{i.interviewer ?? '—'}</TableCell>
                <TableCell>{i.duration_min} min</TableCell>
                <TableCell><Badge variant="secondary" className="capitalize">{i.status}</Badge></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && <Pager total={data.total} skip={skip} limit={PAGE_SIZE} onSkip={setSkip} />}
      </Card>
    </div>
  )
}
