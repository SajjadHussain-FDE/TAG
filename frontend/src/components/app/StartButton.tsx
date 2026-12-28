/** Starts a job's pipeline, or takes you back to where you left it. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Play } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { listMatches, setJdStatus, type Jd } from '@/services'

export function StartButton({ jd, size }: { jd: Jd; size?: 'lg' }) {
  const go = useNavigate()
  const qc = useQueryClient()
  const work = useQuery({ queryKey: ['matches', jd.id, {}], queryFn: () => listMatches(jd.id) })
  const w = work.data
  const picked = !!w?.items.some((m) => m.selected)
  const started = picked || !!w && !!(w.scored || w.pending || w.unranked || w.failed.length)
  const to = picked ? `/matching/${jd.id}?view=selected` : started ? `/matching/${jd.id}` : `/resumes?tab=upload&jd=${jd.id}`
  const start = useMutation({
    // ranking only runs for an Active job
    mutationFn: async () => { if (jd.status !== 'Active') await setJdStatus(jd.id, 'Active') },
    onSuccess: () => { qc.invalidateQueries(); go(to) },
    onError: (e) => toast.error(e.message),
  })
  const closed = jd.status === 'Closed'
  return (
    <>
      {closed && <span className="self-center text-sm text-muted-foreground">Reopen this JD first.</span>}
      <Button size={size} disabled={closed || work.isLoading || start.isPending} onClick={() => start.mutate()}>
        <Play /> Start
      </Button>
    </>
  )
}
