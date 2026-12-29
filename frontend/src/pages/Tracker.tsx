/** Step 6: the candidate table that is mailed out. Resume details are filled in; the recruiter types the rest. */
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy } from 'lucide-react'
import { toast } from 'sonner'
import { buttonClass, Confirm, Empty, GREEN, JdPeople, PageHeader, Query } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { getJd, isSampleJd, listTracker, saveTracker, setJdStatus, type TrackerField, type TrackerRow } from '@/services'

const COLUMNS: [TrackerField, string, string][] = [
  ['name', 'Candidate Name', 'w-44'], ['phone', 'Mobile', 'w-32'], ['email', 'Email', 'w-52'], ['role', 'Current Role', 'w-48'],
  ['totalExp', 'TE (Years)', 'w-24'], ['relevantExp', 'RE (Years)', 'w-24'], ['employer', 'Current Organization', 'w-44'], ['noticePeriod', 'NP', 'w-28'],
  ['location', 'Current Location', 'w-32'], ['preferredLocation', 'Preferred Location', 'w-32'], ['ctc', 'CTC', 'w-24'], ['ectc', 'ECTC', 'w-24'],
  ['rateCard', 'Rate card', 'w-24'],
]

const escape = (s: string) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

/** Inline styles, because a mail client keeps nothing else. The plain version is for places that take only text. */
async function copyTable(rows: string[][]) {
  const head = ['Sno', ...COLUMNS.map(([, label]) => label)]
  const cell = 'border:1px solid #999;padding:4px 8px;'
  const html = `<table style="border-collapse:collapse;font-family:Calibri,Arial,sans-serif;font-size:11pt">
<tr>${head.map((h) => `<th style="${cell}background:#70ad47;color:#fff">${escape(h)}</th>`).join('')}</tr>
${rows.map((r) => `<tr>${r.map((v) => `<td style="${cell}">${escape(v)}</td>`).join('')}</tr>`).join('\n')}
</table>`
  const text = [head, ...rows].map((r) => r.map((v) => v.replace(/\s+/g, ' ')).join('\t')).join('\n')
  try {
    await navigator.clipboard.write([new ClipboardItem({
      'text/html': new Blob([html], { type: 'text/html' }), 'text/plain': new Blob([text], { type: 'text/plain' }),
    })])
    toast.success('Table copied. Paste it into your email.')
  } catch {
    toast.error('Could not copy. Open the app on localhost or over https, and allow clipboard access.')
  }
}

export default function Tracker() {
  const { jdId = '' } = useParams()
  const sample = isSampleJd(jdId)
  return (
    <>
      <PageHeader title="Email tracker" sub="Fill the empty cells, then copy the table into your email. Changes save when you leave a cell." />
      <JdPeople jdId={jdId} />
      {sample ? <Empty text="Sample JDs are view-only." /> : <TrackerTable key={jdId} jdId={jdId} />}
    </>
  )
}

function TrackerTable({ jdId }: { jdId: string }) {
  const qc = useQueryClient()
  const key = ['tracker', jdId]
  const query = useQuery({ queryKey: key, queryFn: () => listTracker(jdId) })
  const [typed, setTyped] = useState<Record<string, string>>({}) // kept even if a save fails
  const save = useMutation({
    scope: { id: `tracker-${jdId}` }, // one at a time, so the last thing typed is what is stored
    mutationFn: ({ id, field, value }: { id: string; field: TrackerField; value: string }) => saveTracker(jdId, id, { [field]: value }),
    onSuccess: (row) => qc.setQueryData<{ items: TrackerRow[] }>(key, (d) => d && { items: d.items.map((r) => (r.candidateId === row.candidateId ? row : r)) }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['jd', jdId] }), // "last worked" changed
    onError: (e) => toast.error(`Not saved: ${e.message}`),
  })
  const go = useNavigate()
  const jd = useQuery({ queryKey: ['jd', jdId], queryFn: () => getJd(jdId) })
  const close = useMutation({
    mutationFn: () => setJdStatus(jdId, 'Closed'),
    onSuccess: () => { toast.success(`${jdId} closed`); qc.invalidateQueries(); go('/jds') },
    onError: (e) => toast.error(e.message),
  })
  const value = (r: TrackerRow, field: TrackerField) => typed[`${r.candidateId}.${field}`] ?? r[field]

  return (
    <Query query={query} isEmpty={(d) => !d.items.length} empty={
      <Empty text="No candidates are selected for this job yet."><Link to={`/matching/${jdId}`} className={buttonClass()}>Go to ranking</Link></Empty>
    }>
      {({ items }) => {
        const blank = items.reduce((n, r) => n + COLUMNS.filter(([f]) => !value(r, f).trim()).length, 0)
        return (
          <div className="grid gap-3">
            <div className="flex flex-wrap items-center justify-end gap-3">
              <span role="status" className="mr-auto text-sm text-muted-foreground">
                {items.length} candidate(s){blank ? `, ${blank} cell(s) still empty` : ''}
              </span>
              <Button onClick={() => copyTable(items.map((r, i) => [String(i + 1), ...COLUMNS.map(([f]) => value(r, f))]))}><Copy /> Copy table</Button>
              {jd.data && jd.data.status !== 'Closed' && <Confirm trigger="Done" className={GREEN} title={`Done with ${jdId}?`} confirm="Close JD"
                text="This closes the job. You can reopen it from its Key skills page." disabled={close.isPending} onConfirm={() => close.mutate()} />}
            </div>
            <Card className="overflow-x-auto p-0">
              <table className="w-max min-w-full border-collapse text-sm">
                <thead>
                  <tr className="bg-[#70ad47] text-left text-white">
                    <th className="px-3 py-2 font-semibold">Sno</th>
                    {COLUMNS.map(([f, label]) => <th key={f} className="border-l border-white/40 px-2 py-2 font-semibold whitespace-nowrap">{label}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {items.map((r, i) => (
                    <tr key={r.candidateId} className="border-b">
                      <td className="px-3 py-1 text-muted-foreground">{i + 1}</td>
                      {COLUMNS.map(([f, label, width]) => (
                        <td key={f} className="border-l p-1">
                          <input aria-label={`${label} for ${r.name}`} maxLength={200} value={value(r, f)}
                            onChange={(e) => setTyped((p) => ({ ...p, [`${r.candidateId}.${f}`]: e.target.value }))}
                            // a save still on its way may hold an older text, so an edit back to the stored value is sent too
                            onBlur={(e) => { if (typed[`${r.candidateId}.${f}`] !== undefined && (e.target.value.trim() !== r[f] || save.isPending)) save.mutate({ id: r.candidateId, field: f, value: e.target.value }) }}
                            className={`${width} rounded border border-transparent bg-transparent px-1.5 py-1 hover:border-input focus:border-primary focus:bg-card ${value(r, f) ? '' : 'bg-amber-50'}`} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </div>
        )
      }}
    </Query>
  )
}
