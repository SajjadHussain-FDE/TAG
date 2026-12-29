/** Starts a job's pipeline, or takes you back to where you left it. */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Play } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { setJdStatus, type Jd } from '@/services'

export function StartButton({ jd, size, label = 'Start', resume }: { jd: Jd; size?: 'lg'; label?: string; resume?: boolean }) {
  const go = useNavigate()
  const qc = useQueryClient()
  // `resume` carries on where the job was left; without it this is just the step after the key skills
  const to = resume && jd.stage === 'Formatted' ? `/tracker/${jd.id}`
    : jd.stage === 'Formatted' || jd.stage === 'Ranked' || jd.stage === 'Resumes uploaded' ? `/matching/${jd.id}` : `/resumes?tab=upload&jd=${jd.id}`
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
      <Button size={size} disabled={closed || start.isPending} onClick={() => start.mutate()}>
        <Play /> {label}
      </Button>
    </>
  )
}
