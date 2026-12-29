/** Seed data: the wireframe's sample records (JD-1042, Rahul Sharma, 88.75%) plus enough around them to fill every list. */
import type { Candidate, Category, Evidence, Issue, Jd, Match, Pdf, Resume, ResumeText, Submission } from '../types'

const ago = (days: number, hours = 0) => new Date(Date.now() - (days * 24 + hours) * 3_600_000).toISOString()

export const CUSTOMERS = ['ABC Bank', 'Globex Retail', 'Nordwind Insurance']

const jd = (id: string, o: Partial<Jd> & Pick<Jd, 'customer' | 'title' | 'status'>): Jd => ({
  id, minExp: 5, maxExp: 8, location: 'Hyderabad', workMode: 'Hybrid', mandatory: [], preferred: [], fileName: '', jdText: '', roleDomain: '', summary: '', domainNote: '', certifications: [], qualification: '', sample: true,
  version: 1, recruiter: 'Asha Rao', updatedAt: ago(2), evaluated: 0, shortlisted: 0, ...o,
})

export const JDS: Jd[] = [
  jd('JD-1042', {
    customer: 'ABC Bank', title: 'Senior Java Developer', status: 'Active', minExp: 7, maxExp: 10, mandatory: ['Java', 'Spring Boot'],
    preferred: ['AWS', 'PostgreSQL', 'Kafka'], fileName: 'ABC_Bank_Senior_Java_JD.docx', updatedAt: ago(0, 3), evaluated: 32, shortlisted: 5,
  }),
  jd('JD-1043', {
    customer: 'Nordwind Insurance', title: 'Data Engineer', status: 'Active', location: 'Pune', mandatory: ['Python', 'SQL'],
    preferred: ['Spark', 'Airflow'], recruiter: 'Karan Mehta', updatedAt: ago(3),
  }),
  jd('JD-1044', {
    customer: 'ABC Bank', title: 'QA Automation Lead', status: 'Draft', location: 'Bengaluru', mandatory: ['Selenium'],
    preferred: ['Java'], updatedAt: ago(5),
  }),
  jd('JD-1039', {
    customer: 'Globex Retail', title: 'React Developer', status: 'Closed', location: 'Remote', workMode: 'Remote', mandatory: ['React', 'TypeScript'],
    recruiter: 'Karan Mehta', updatedAt: ago(21),
  }),
]

const text = (summary: string, education: string, skills: string, experience: string): ResumeText => ({ summary, education, skills, experience })

const person = (id: string, o: Partial<Candidate> & Pick<Candidate, 'name' | 'experience' | 'source' | 'status' | 'role' | 'employer' | 'skills'>): Candidate => {
  const mail = o.name.toLowerCase().replace(/[^a-z]+/g, '.')
  return {
    id, email: `${mail}@example.com`, phone: '+91 90000 00000', location: 'Hyderabad', fileName: `${o.name.replace(/ /g, '_')}.docx`,
    uploadedAt: ago(4),
    original: text(`${o.role} experienced in ${o.skills.slice(0, 3).join(', ')}.`, 'B.Tech, Computer Science', o.skills.join(', '), `${o.employer}: ${o.role}`),
    ...o,
  }
}

export const CANDIDATES: Candidate[] = [
  person('RES-10001', {
    name: 'Rahul Sharma', experience: 8.1, source: 'Naukri upload', status: 'Parsed', role: 'Senior Java Developer', employer: 'XYZ Ltd',
    skills: ['Java', 'Spring Boot', 'REST APIs', 'AWS'], phone: '+91 98480 12345', uploadedAt: ago(1),
    original: text(
      'Java developer working on backend services and APIs.',
      'B.Tech, Computer Science, JNTU Hyderabad, 2018',
      'Java, Spring Boot, REST APIs, AWS, PostgreSQL',
      'XYZ Ltd, Senior Java Developer, May 2022 – Present\n- Built Spring Boot microservices with REST APIs, deployed on AWS.\n\n' +
        'ABC Tech, Java Developer, Jan 2020 – Jun 2022\n- Developed Java services for a banking payments platform.\n\n' +
        'Nova Soft, Associate Developer, Nov 2018 – Dec 2019\n- Maintained Java web applications backed by PostgreSQL.',
    ),
  }),
  person('RES-10002', { name: 'Priya Nair', experience: 6.5, source: 'Internal repository', status: 'Parsed', role: 'Java Developer', employer: 'Initech', skills: ['Java', 'Hibernate', 'REST APIs', 'SQL'] }),
  person('RES-10003', { name: 'Arun Kumar', experience: 9.0, source: 'Naukri upload', status: 'Duplicate review', role: 'Backend Developer', employer: 'Umbrella Systems', skills: ['Java', 'Spring', 'Kafka'], duplicateOf: 'RES-10007' }),
  person('RES-10004', { name: 'Sneha Reddy', experience: 7.8, source: 'Internal repository', status: 'Parsed', role: 'Senior Java Developer', employer: 'Contoso', skills: ['Java', 'Spring Boot', 'PostgreSQL', 'Kafka'] }),
  person('RES-10005', { name: 'Vikram Iyer', experience: 10.2, source: 'Other', status: 'Parsed', role: 'Technical Lead', employer: 'Fabrikam', location: 'Bengaluru', skills: ['Java', 'Spring Boot', 'AWS', 'Microservices'] }),
  person('RES-10006', { name: 'Meera Das', experience: 0, source: 'Naukri upload', status: 'Failed', role: '', employer: '', skills: [], location: '' }),
  person('RES-10007', { name: 'Arun Kumar', experience: 8.4, source: 'Internal repository', status: 'Parsed', role: 'Backend Developer', employer: 'Umbrella Systems', skills: ['Java', 'Spring'], uploadedAt: ago(200) }),
]

const scores = (technical: number, experience: number, responsibilities: number, domain: number, education: number, certifications: number): Record<Category, number> =>
  ({ technical, experience, responsibilities, domain, education, certifications })
const ev = (skill: string, state: Evidence['state'], snippet = '', section: Evidence['section'] = 'experience'): Evidence => ({ skill, state, snippet, section })
const AWS_LINE = 'Built Spring Boot microservices with REST APIs, deployed on AWS.'

export const MATCHES: Match[] = [
  {
    jdId: 'JD-1042', candidateId: 'RES-10001', score: 88.75, scores: scores(95, 90, 85, 90, 100, 60), mandatory: 'Pass',
    evidence: [
      ev('Java', 'matched', 'Developed Java services for a banking payments platform.'),
      ev('Spring Boot', 'matched', AWS_LINE), ev('REST APIs', 'matched', AWS_LINE), ev('AWS', 'matched', AWS_LINE),
      ev('PostgreSQL', 'matched', 'Maintained Java web applications backed by PostgreSQL.'),
      ev('Kafka', 'missing'),
    ],
    gaps: ['Kafka not evidenced', 'Certification evidence limited'],
  },
  {
    jdId: 'JD-1042', candidateId: 'RES-10004', score: 86.5, scores: scores(90, 85, 85, 80, 100, 80), mandatory: 'Pass',
    evidence: [...['Java', 'Spring Boot', 'Kafka'].map((s) => ev(s, 'matched', 'Java, Spring Boot, PostgreSQL, Kafka', 'skills')), ev('AWS', 'missing')],
    gaps: ['AWS not evidenced'],
  },
  {
    jdId: 'JD-1042', candidateId: 'RES-10005', score: 78, scores: scores(85, 75, 80, 60, 100, 60), mandatory: 'Pass',
    evidence: [...['Java', 'Spring Boot', 'AWS'].map((s) => ev(s, 'matched', 'Java, Spring Boot, AWS, Microservices', 'skills')), ev('Kafka', 'missing')],
    gaps: ['Kafka not evidenced', 'Banking domain not evidenced'],
  },
  {
    jdId: 'JD-1042', candidateId: 'RES-10002', score: 71.25, scores: scores(70, 75, 75, 60, 100, 40), mandatory: 'Partial',
    evidence: [ev('Java', 'matched', 'Java, Hibernate, REST APIs, SQL', 'skills'), ev('Spring Boot', 'partial', 'Java, Hibernate, REST APIs, SQL', 'skills'), ev('AWS', 'missing')],
    gaps: ['Spring Boot only partly evidenced', 'AWS not evidenced'],
  },
  {
    jdId: 'JD-1042', candidateId: 'RES-10007', score: 58, scores: scores(55, 70, 60, 40, 100, 20), mandatory: 'Fail',
    evidence: [ev('Java', 'matched', 'Java, Spring', 'skills'), ev('Spring Boot', 'missing')],
    gaps: ['Spring Boot not evidenced'],
  },
]

const issue = (id: string, o: Pick<Issue, 'severity' | 'title' | 'detail' | 'action' | 'section' | 'originalText' | 'suggestion'>): Issue =>
  ({ id, candidateId: 'RES-10001', resolution: 'Open', note: '', assignedTo: '', history: [], ...o })

export const ISSUES: Issue[] = [
  issue('ISS-1', {
    severity: 'High', title: 'Employment date overlap', detail: 'ABC Tech: Jan 2020–Jun 2022; XYZ Ltd: May 2022–Present', action: 'Verify with candidate',
    section: 'experience', originalText: 'ABC Tech, Java Developer, Jan 2020 – Jun 2022\nXYZ Ltd, Senior Java Developer, May 2022 – Present',
    suggestion: 'Ask the candidate to confirm the joining and leaving months. No date is changed until they confirm.',
  }),
  issue('ISS-2', {
    severity: 'Medium', title: 'Experience calculation', detail: 'Resume states 9 years; parsed timeline indicates 8.1 years', action: 'Confirm career dates',
    section: 'summary', originalText: 'Resume header: "9 years of experience"',
    suggestion: 'Confirm the career dates with the candidate. The optimized resume uses the 8.1 years the timeline supports.',
  }),
  issue('ISS-3', {
    severity: 'Low', title: 'Professional summary', detail: 'Summary does not highlight Spring Boot project evidence', action: 'Promote verified evidence',
    section: 'summary', originalText: 'Java developer working on backend services and APIs.',
    suggestion: 'Java professional with 8+ years of experience in backend application development, including Spring Boot microservices and REST APIs on AWS.',
  }),
]

const resume = (id: string, o: Pick<Resume, 'candidateId' | 'status' | 'version' | 'submissionId'>): Resume => ({
  id, jdId: 'JD-1042', template: 'Corporate v1.2', sections: { ...CANDIDATES.find((x) => x.id === o.candidateId)!.original }, optimizedScore: 91.5,
  updatedAt: ago(1), markers: { summary: 'Source resume', education: 'Source resume', skills: 'Source resume', experience: 'Source resume' }, ...o,
})

const rahul = resume('OPT-1001', { candidateId: 'RES-10001', status: 'Draft', version: 3, submissionId: '' })
rahul.sections.summary = 'Java professional with 8+ years of experience in backend application development.'
rahul.markers.summary = 'Recruiter-confirmed addition'
rahul.sections.skills = 'Java, Spring Boot, REST APIs, AWS'

export const RESUMES: Resume[] = [
  rahul,
  resume('OPT-1002', { candidateId: 'RES-10004', status: 'Pending approval', version: 2, submissionId: 'SUB-2026-0147' }),
  resume('OPT-1003', { candidateId: 'RES-10005', status: 'Approved', version: 3, submissionId: 'SUB-2026-0141' }),
]

export const SUBMISSIONS: Submission[] = [
  { id: 'SUB-2026-0147', resumeId: 'OPT-1002', resumeVersion: 2, checksum: 'mock-9f31c2', status: 'Pending', submittedBy: 'Asha Rao', submittedAt: ago(0, 6) },
  {
    id: 'SUB-2026-0141', resumeId: 'OPT-1003', resumeVersion: 3, checksum: 'mock-4ab07e', status: 'Approved', submittedBy: 'Karan Mehta', submittedAt: ago(3),
    decision: { by: 'Meena Shah', at: ago(2), comments: 'Good to share with the customer.' },
  },
]

export const PDFS: Record<string, Pdf> = {}
