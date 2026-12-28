import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import type { ResumeText, ResumeView } from '@/services'

export const SECTIONS: [keyof ResumeText, string][] = [
  ['summary', 'Professional Summary'], ['education', 'Educational Qualification'], ['skills', 'Technical Skills'], ['experience', 'Work Experience'],
]

export function ResumeDoc({ name, title, text }: { name: string; title: string; text: ResumeText }) {
  return (
    <article className="grid gap-4 rounded-lg border bg-white p-5 text-sm">
      <header className="border-b-4 border-[#d5e3f7] pb-3 text-center">
        <h3 className="text-lg font-bold tracking-wide text-sidebar uppercase">{name}</h3>
        <p className="font-semibold text-primary">{title}</p>
      </header>
      {SECTIONS.map(([k, label]) => (
        <section key={k}>
          <h4 className="mb-1 text-xs font-bold text-sidebar uppercase">{label}</h4>
          <p className="whitespace-pre-line">{text[k] || '—'}</p>
        </section>
      ))}
    </article>
  )
}

/** Original and optimized side by side, plus what changed. */
export function Comparison({ resume }: { resume: ResumeView }) {
  const { candidate, jd, sections } = resume
  const changed = SECTIONS.filter(([k]) => sections[k] !== candidate.original[k])
  return (
    <div className="grid gap-3">
      <p className="rounded-lg bg-[#eef4fd] px-4 py-2 text-sm">
        <b>Change summary:</b> {changed.length ? changed.map(([k, label]) => `${label} (${resume.markers[k]})`).join(', ') : 'No sections differ from the original.'}
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="grid content-start gap-1">
          <h3 className="text-sm font-semibold">Original resume (read-only)</h3>
          <ResumeDoc name={candidate.name} title={candidate.role} text={candidate.original} />
        </div>
        <div className="grid content-start gap-1">
          <h3 className="text-sm font-semibold">Optimized, version {resume.version}</h3>
          <ResumeDoc name={candidate.name} title={jd.title} text={sections} />
        </div>
      </div>
    </div>
  )
}

export type DocView = 'original' | 'optimized' | 'compare'

export function DocDialog({ resume, view, onClose }: { resume: ResumeView; view: DocView | null; onClose: () => void }) {
  const title = view === 'original' ? 'Original resume' : view === 'optimized' ? 'Optimized resume (DOCX preview)' : 'Compare versions'
  return (
    <Dialog open={!!view} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className={`max-h-[85vh] overflow-y-auto ${view === 'compare' ? 'sm:max-w-5xl' : 'sm:max-w-2xl'}`}>
        <DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>Mock preview: no document file is generated.</DialogDescription></DialogHeader>
        {view === 'compare' && <Comparison resume={resume} />}
        {view === 'original' && <ResumeDoc name={resume.candidate.name} title={resume.candidate.role} text={resume.candidate.original} />}
        {view === 'optimized' && <ResumeDoc name={resume.candidate.name} title={resume.jd.title} text={resume.sections} />}
      </DialogContent>
    </Dialog>
  )
}
