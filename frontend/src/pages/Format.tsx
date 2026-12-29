/** Step 5: the selected resumes, cleaned up and written into the company template. */
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { toast } from 'sonner'
import { buttonClass, Empty, JdPeople, PageHeader, Panel, Query, Status, TextLink } from '@/components/app/kit'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { getProfile, isSampleJd, listFormatted, profileFile, profileZip, runFormatting, undoFormatting, type Formatted, type ProfilePreview } from '@/services'

const busy = (f: Formatted) => f.status === 'Queued' || f.status === 'Working'
const fail = (e: Error) => toast.error(e.message)

async function save(file: Promise<Blob>, name: string) {
  try {
    const url = URL.createObjectURL(await file)
    Object.assign(document.createElement('a'), { href: url, download: name }).click()
    setTimeout(() => URL.revokeObjectURL(url), 10_000)
  } catch (e) {
    fail(e as Error)
  }
}

export default function Format() {
  const { jdId = '' } = useParams()
  const qc = useQueryClient()
  const sample = isSampleJd(jdId)
  const [reviewing, setReviewing] = useState<Formatted>()
  const query = useQuery({
    queryKey: ['formatted', jdId], queryFn: () => listFormatted(jdId), enabled: !sample,
    refetchInterval: (q) => (q.state.data?.items.some(busy) ? 2000 : false),
  })
  const run = useMutation({ mutationFn: (o: { again?: boolean; auto?: boolean }) => runFormatting(jdId, o), onSuccess: () => { qc.invalidateQueries({ queryKey: ['formatted', jdId] }); qc.invalidateQueries({ queryKey: ['jd', jdId] }) }, onError: fail })
  // once per visit, never tied to the results: a failed resume would otherwise start again for ever
  const started = useRef('')
  const { mutate } = run
  useEffect(() => {
    if (sample || started.current === jdId) return
    started.current = jdId
    mutate({ auto: true })
  }, [jdId, sample, mutate])

  const empty = <Empty text="No candidates are selected for this job yet."><Link to={`/matching/${jdId}`} className={buttonClass()}>Go to ranking</Link></Empty>
  return (
    <>
      <PageHeader title="Format & optimize" sub="The selected resumes in the Intelligenz IT format, without email or phone. Review the changes, then download." />
      <JdPeople jdId={jdId} />
      {sample ? <Empty text="Sample JDs are view-only." /> : (
        <Query query={query} isEmpty={(d) => !d.items.length} empty={empty}>
          {(d) => (
            <Panel title={`${d.items.length} selected`}
              actions={<div className="flex flex-wrap gap-2">
                {d.items.some((f) => f.status === 'Failed') && <Button variant="outline" disabled={run.isPending} onClick={() => run.mutate({})}>Try failed again</Button>}
                {d.items.some((f) => f.status === 'Done' && f.unpolished) && <Button variant="outline" disabled={run.isPending || d.items.some(busy)} onClick={() => run.mutate({ again: true })}>Check again</Button>}
                <Button disabled={!d.items.some((f) => f.status === 'Done')} onClick={() => save(profileZip(jdId), `${jdId}_profiles.zip`)}>
                  <Download /> Download all ({d.items.filter((f) => f.status === 'Done').length} of {d.items.length})
                </Button>
              </div>}>
              <ul className="grid divide-y">
                {d.items.map((f) => (
                  <li key={f.candidateId} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                    <span className="min-w-48 font-medium"><TextLink to={`/resumes/${f.candidateId}`}>{f.name}</TextLink></span>
                    <span className="flex-1">
                      {busy(f) ? <span role="status" className="text-muted-foreground">Formatting…</span>
                        : f.status === 'Done' ? <><Status value="Pass" label="Ready" /> <span className="text-muted-foreground">{f.changes} line(s) reworded{f.unpolished ? `, ${f.unpolished} not checked` : ''}</span></>
                          : f.status === 'Failed' ? <><Status value="Failed" /> <span className="text-destructive">{f.error}</span></>
                            : <span className="text-muted-foreground">Waiting</span>}
                    </span>
                    <Button variant="outline" disabled={f.status !== 'Done'} onClick={() => setReviewing(f)}>Review</Button>
                    <Button disabled={f.status !== 'Done'} onClick={() => save(profileFile(jdId, f.candidateId), f.fileName)}><Download /> Download</Button>
                  </li>
                ))}
              </ul>
              <Link to={`/tracker/${jdId}`} className={buttonClass({ className: 'self-end' })}>Next: email tracker</Link>
            </Panel>
          )}
        </Query>
      )}
      <Dialog open={!!reviewing} onOpenChange={(open) => !open && setReviewing(undefined)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
          {reviewing && <Review jdId={jdId} item={reviewing} />}
        </DialogContent>
      </Dialog>
    </>
  )
}

function Review({ jdId, item }: { jdId: string; item: Formatted }) {
  const qc = useQueryClient()
  const key = ['profile', jdId, item.candidateId]
  const query = useQuery({ queryKey: key, queryFn: () => getProfile(jdId, item.candidateId) })
  const lines = (p: ProfilePreview) => p.sections.flatMap((s) => s.blocks)
  const undo = useMutation({
    mutationFn: (ids: number[]) => undoFormatting(jdId, item.candidateId, ids),
    onSuccess: () => Promise.all([qc.invalidateQueries({ queryKey: key }), qc.invalidateQueries({ queryKey: ['formatted', jdId] }), qc.invalidateQueries({ queryKey: ['jd', jdId] })]),
    onError: fail,
  })
  return (
    <>
      <DialogHeader>
        <DialogTitle>{item.name}</DialogTitle>
        <DialogDescription>Reworded lines are highlighted. Tick “Keep original” wherever the new wording changes the meaning.</DialogDescription>
      </DialogHeader>
      <Query query={query}>
        {(p) => (
          <div className="grid gap-4">
            {p.sections.map((s, i) => (
              <section key={i} className="grid gap-1.5">
                {s.title && <h3 className="border-b pb-1 text-xs font-bold text-primary">{s.title}</h3>}
                {s.blocks.map((b) => (b.changed ? (
                  <div key={b.id} className="grid gap-1 rounded-lg bg-[#eef4fd] p-2">
                    <p className={b.undone ? 'text-muted-foreground line-through' : ''}>{b.text}</p>
                    <p className={b.undone ? '' : 'text-xs text-muted-foreground'}>Original: {b.original}</p>
                    <label className="flex items-center gap-2 text-xs font-medium">
                      <Checkbox checked={b.undone} disabled={undo.isPending} onCheckedChange={(v) => {
                        const ids = lines(p).filter((x) => x.undone && x.id !== b.id).map((x) => x.id)
                        undo.mutate(v === true ? [...ids, b.id] : ids)
                      }} />
                      Keep original
                    </label>
                  </div>
                ) : (
                  <p key={b.id} className={b.kind === 'job' || b.kind === 'sub' ? 'pt-1 font-semibold' : b.kind === 'bullet' ? 'pl-3' : ''}>
                    {b.kind === 'bullet' && '• '}{b.text}
                    {b.flag && <span className="ml-2 rounded bg-amber-100 px-1 text-xs">Contact details were removed from this line: check it</span>}
                  </p>
                )))}
              </section>
            ))}
            {p.left.length > 0 && (
              <details className="text-xs text-muted-foreground">
                <summary className="cursor-pointer">Left out ({p.left.length}): contact details and page numbers</summary>
                <ul className="pt-1">{p.left.map((l, i) => <li key={i}>{l}</li>)}</ul>
              </details>
            )}
            <Button className="justify-self-end" disabled={undo.isPending} onClick={() => save(profileFile(jdId, item.candidateId), item.fileName)}><Download /> Download Word file</Button>
          </div>
        )}
      </Query>
    </>
  )
}
