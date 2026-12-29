/** In-browser stand-in for the database. Kept in sessionStorage so changes survive a refresh or a second sign-in in the same tab. */
import { CANDIDATES, ISSUES, JDS, MATCHES, PDFS, RESUMES, SUBMISSIONS } from './data'

// One copy per person: it caches their JDs, and every company has its own JD-2001.
let KEY = 'intellitalent_mock_v2'

const seed = () => ({
  jds: JDS, candidates: CANDIDATES, matches: MATCHES, issues: ISSUES, resumes: RESUMES, submissions: SUBMISSIONS, pdfs: PDFS,
  seq: { jd: 1045, res: 10008, opt: 1004, sub: 148, pdf: 1 },
})
export type Db = ReturnType<typeof seed>

let db: Db | null = null

export function setStoreOwner(tenantId: string, userId: string) {
  KEY = `intellitalent_mock_v2:${tenantId}:${userId}`
  db = null
}

function load(): Db {
  if (!db) {
    const saved = sessionStorage.getItem(KEY)
    db = saved ? (JSON.parse(saved) as Db) : structuredClone(seed())
  }
  return db
}

const delay = () => new Promise((r) => setTimeout(r, 200))

/** Callers get copies, so a page can never change the store by accident. */
export async function read<T>(fn: (d: Db) => T): Promise<T> {
  await delay()
  return structuredClone(fn(load()))
}

/** All or nothing: a rule that throws half way leaves the store untouched. */
export async function write<T>(fn: (d: Db) => T): Promise<T> {
  await delay()
  const draft = structuredClone(load())
  const out = fn(draft)
  sessionStorage.setItem(KEY, JSON.stringify(draft))
  db = draft
  return structuredClone(out)
}
