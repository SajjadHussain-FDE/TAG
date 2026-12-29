/** Shapes the UI needs from the backend. The mock in ./mock implements them; a real API should return the same. */

export type JdStatus = 'Draft' | 'Validated' | 'Active' | 'Closed'
export interface JdInput {
  customer: string; title: string; minExp: number | null; maxExp: number | null; location: string; workMode: string
  mandatory: string[]; preferred: string[]; status: JdStatus; fileName: string
  jdText: string; roleDomain: string; summary: string; domainNote: string; certifications: string[]; qualification: string
}
export interface Jd extends JdInput {
  id: string; version: number; recruiter: string; updatedAt: string; evaluated: number; shortlisted: number
  /** `recruiter` is the owner's name. Sample records lack these, and unassigned jobs have no ownerId. */
  ownerId?: string; lastWorked?: { id: string; name: string; at: string }; workedBy?: string[]
  /** How far the job has got; sample records have none. */
  stage?: 'Key skills' | 'Resumes uploaded' | 'Ranked' | 'Formatted' | 'Closed'
  /** Built-in demo record: read-only, not stored on the server. */
  sample?: boolean
}
/** What the AI read from a JD. Anything it could not back with the JD's own words is blank or only suggested. */
export interface Extraction extends Pick<Jd, 'title' | 'roleDomain' | 'summary' | 'domainNote' | 'mandatory' | 'preferred' | 'minExp' | 'maxExp' | 'location' | 'workMode' | 'certifications' | 'qualification'> {
  suggested: string[]; warnings: string[]
  /** skill, certification or qualification -> the JD sentence it came from */
  evidence: Record<string, string>
}

export type CandidateSource = 'Naukri upload' | 'Internal repository' | 'Other'
export interface Job { employer: string; title: string; start: string; end: string; achievements: string[]; quote: string }
/** What parsing read from the resume. Anything the document does not say is left out. */
export interface Profile {
  summary: string; experience: Job[]
  education: { degree: string; institution: string; year: string; quote: string }[]
  projects: { name: string; description: string; quote: string }[]
  certifications: string[]; links?: string[]
  /** skill -> the resume line it came from */
  evidence: Record<string, string>
  statedYears: number | null; calculatedYears: number | null
}
export type CandidateStatus = 'Uploaded' | 'Parsing' | 'Parsed' | 'Failed' | 'Duplicate review'
export interface ResumeText { summary: string; education: string; skills: string; experience: string }
export interface Candidate {
  id: string; name: string; email: string; phone: string; role: string; location: string; experience: number
  employer: string; skills: string[]; source: CandidateSource; status: CandidateStatus; fileName: string
  duplicateOf?: string; uploadedAt: string
  /** The uploaded document's text. Immutable. */
  original: ResumeText
  /** Set on uploaded resumes; the built-in sample candidates have none of these. */
  jdId?: string; jdTitle?: string; jdDeleted?: boolean; error?: string; warnings?: string[]; profile?: Profile | null
}
export interface UploadResult { items: Candidate[]; skipped: { name: string; reason: string }[] }

export type Compliance = 'Pass' | 'Partial' | 'Fail'
export type Category = 'technical' | 'experience' | 'responsibilities' | 'domain' | 'education' | 'certifications'
/** One JD requirement checked against the resume. Sample records have a `section`; ranked uploads have a `kind`. */
export interface Evidence { skill: string; state: 'matched' | 'partial' | 'missing'; snippet: string; section?: keyof ResumeText; kind?: string }
export interface Match {
  jdId: string; candidateId: string; score: number
  /** null: the JD asks for nothing in that category. */
  scores: Record<Category, number | null>
  mandatory: Compliance; evidence: Evidence[]; gaps: string[]
  confidence?: 'High' | 'Medium' | 'Low'; stale?: boolean
  /** Picked by the recruiter for formatting. */
  selected?: boolean
}
export interface RankedMatch extends Match { candidate: Candidate }
export type TrackerField = 'name' | 'phone' | 'email' | 'role' | 'totalExp' | 'relevantExp' | 'employer' | 'noticePeriod' | 'location' | 'preferredLocation' | 'ctc' | 'ectc' | 'rateCard'
export type TrackerRow = Record<TrackerField, string> & { candidateId: string }
export interface Formatted { candidateId: string; name: string; status: '' | 'Queued' | 'Working' | 'Done' | 'Failed'; error: string; changes: number; unpolished: number; fileName: string }
export interface ProfileLine { id: number; kind: 'para' | 'bullet' | 'job' | 'sub'; text: string; original: string; changed: boolean; undone: boolean; flag: boolean }
export interface ProfilePreview { name: string; fileName: string; sections: { title: string; blocks: ProfileLine[] }[]; left: string[]; unpolished: number }
export interface RankingState { pending: number; failed: { id: string; name: string; error: string }[]; unranked: number; stale: number }

export type Severity = 'High' | 'Medium' | 'Low'
export type Resolution = 'Open' | 'Confirmed' | 'Corrected' | 'Dismissed'
export interface Issue {
  id: string; candidateId: string; severity: Severity; title: string; detail: string; action: string
  section: keyof ResumeText; originalText: string; suggestion: string; resolution: Resolution
  note: string; assignedTo: string; history: { by: string; at: string; what: string }[]
}

export type ResumeStatus = 'Draft' | 'Pending approval' | 'Changes requested' | 'Approved' | 'Rejected'
export type Marker = 'Source resume' | 'Recruiter-confirmed addition'
export interface Resume {
  id: string; candidateId: string; jdId: string; template: string; version: number; status: ResumeStatus
  sections: ResumeText; markers: Record<keyof ResumeText, Marker>
  optimizedScore: number; submissionId: string; updatedAt: string
}
export interface ResumeView extends Resume { candidate: Candidate; jd: Jd; initialScore: number; mandatory: Compliance }

export type SubmissionStatus = 'Pending' | 'Approved' | 'Changes requested' | 'Rejected' | 'Invalidated'
export type Decision = 'Approved' | 'Changes requested' | 'Rejected'
export interface Submission {
  id: string; resumeId: string; resumeVersion: number; checksum: string; status: SubmissionStatus
  submittedBy: string; submittedAt: string; decision?: { by: string; at: string; comments: string }
}
export interface SubmissionView extends Submission { resume: ResumeView; openFactualIssues: number }

export interface PdfOptions { branding: boolean; pageNumbers: boolean; store: boolean; notify: boolean }
export interface Pdf { id: string; fileName: string; generatedAt: string; version: number; checksum: string; options: PdfOptions }
export interface DocumentView { resume: ResumeView; fileName: string; approvalVersion: number | null; pdf?: Pdf }

export interface DashboardQuery { days?: number; customer?: string; status?: JdStatus | '' }
export interface Dashboard {
  kpis: { activeJds: number; resumesProcessed: number; above85: number; pendingApprovals: number }
  distribution: { band: string; count: number }[]
  queue: { label: string; to: string }[]
  activity: { jdId: string; title: string; evaluated: number; shortlisted: number; updatedAt: string; status: JdStatus | NonNullable<Jd['stage']> }[]
  customers: string[]
}
