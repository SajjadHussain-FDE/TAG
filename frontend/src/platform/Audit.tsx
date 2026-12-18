import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Pager } from '@/components/Pager'
import { Card } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { papi, when } from './api'

const SIZE = 50

export default function Audit() {
  const [skip, setSkip] = useState(0)
  const { data, isLoading, error } = useQuery({ queryKey: ['audit', skip], queryFn: () => papi.audit({ limit: SIZE, skip }), placeholderData: keepPreviousData })
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="mb-1 text-xl font-semibold">Audit log</h1>
      <p className="mb-4 text-sm text-muted-foreground">Every operator sign-in, failure and change, newest first. It cannot be edited from here.</p>
      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow><TableHead>When</TableHead><TableHead>Action</TableHead><TableHead>Operator</TableHead><TableHead>Target</TableHead><TableHead>IP</TableHead></TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="text-muted-foreground">Loading…</TableCell></TableRow>}
            {error && <TableRow><TableCell colSpan={5} className="text-red-600">{(error as Error).message}</TableCell></TableRow>}
            {data?.items.map((a) => (
              <TableRow key={a.id}>
                <TableCell className="whitespace-nowrap">{when(a.at)}</TableCell>
                <TableCell className={a.action.includes('fail') || a.action.includes('locked') ? 'text-red-600' : ''}>{a.action}</TableCell>
                <TableCell>{a.operator_email || '—'}</TableCell>
                <TableCell>{a.target ?? '—'}{Object.keys(a.meta).length > 0 && <div className="text-xs text-muted-foreground">{JSON.stringify(a.meta)}</div>}</TableCell>
                <TableCell className="font-mono text-xs">{a.ip}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && <Pager total={data.total} skip={skip} limit={SIZE} onSkip={setSkip} />}
      </Card>
    </div>
  )
}
