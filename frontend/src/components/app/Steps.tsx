/** The hiring pipeline of one job, left to right. Which job and step you are on comes from the address. */
import { Link, useLocation } from 'react-router-dom'
import { Check } from 'lucide-react'
import { isSampleJd } from '@/services'

const STEPS: [string, (jd: string) => string][] = [
  ['Job description', (jd) => `/jds/${jd}/edit`],
  ['Key skills', (jd) => `/jds/${jd}`],
  ['Upload resumes', (jd) => `/resumes?tab=upload&jd=${jd}`],
  ['Rank & select', (jd) => `/matching/${jd}`],
  ['Format & optimize', (jd) => `/format/${jd}`],
  ['Email tracker', (jd) => `/tracker/${jd}`],
]

/** null when no single job is in view. `jd` is '' while a new one is being written. */
function where(path: string, params: URLSearchParams): { jd: string; step: number } | null {
  const [page, id, extra] = path.split('/').slice(1)
  if (page === 'jds' && id) return id === 'new' ? { jd: '', step: 0 } : { jd: id, step: extra === 'edit' ? 0 : 1 }
  if (page === 'resumes' && !id && params.get('jd')) return { jd: params.get('jd')!, step: 2 }
  if (page === 'matching' && id) return { jd: id, step: 3 }
  if (page === 'format' && id) return { jd: id, step: 4 }
  if (page === 'tracker' && id) return { jd: id, step: 5 }
  return null
}

export function Steps() {
  const { pathname, search } = useLocation()
  const at = where(pathname, new URLSearchParams(search))
  if (!at || isSampleJd(at.jd)) return null
  return (
    <nav aria-label="Hiring steps" className="mb-5 overflow-x-auto">
      <ol className="flex min-w-max items-center gap-1">
        {STEPS.map(([label, to], i) => {
          const current = i === at.step
          const done = i < at.step
          const body = (
            <>
              <span className={`grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold ${current ? 'bg-primary text-white' : done ? 'bg-green-100 text-green-800' : 'bg-slate-200 text-slate-600'}`}>
                {done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className={current ? 'font-semibold text-sidebar' : 'text-muted-foreground'}>{label}</span>
            </>
          )
          const box = `flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm whitespace-nowrap ${current ? 'bg-card ring-1 ring-primary/40' : ''}`
          return (
            <li key={label} className="flex items-center gap-1">
              {i > 0 && <span aria-hidden className={`h-px w-5 ${i <= at.step ? 'bg-primary/50' : 'bg-slate-300'}`} />}
              {at.jd
                ? <Link to={to(at.jd)} aria-current={current ? 'step' : undefined} className={`${box} hover:bg-card`}>{body}</Link>
                : <span aria-current={current ? 'step' : undefined} className={box}>{body}</span>}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
