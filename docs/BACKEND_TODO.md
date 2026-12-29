# Backend to-do

Every screen gets its data from `frontend/src/services/index.ts`. Today each function reads an in-browser mock
(`services/mock/`, kept in `sessionStorage`). To make one real, replace its body with an API call that returns the same
type from `services/types.ts`, then delete what it no longer needs from the mock.

## Do first (everything depends on it)

1. **Permissions.** Add capabilities to `backend/app/permissions.py`: `approvals.decide` for `manager` only, and
   `data.export` for `manager` and `tenant_admin`. Today both are only hidden buttons (`useRole()` in `components/app/kit.tsx`).
2. **Collections** behind `repo.py`, with `tenant_id` indexes, plus audit entries (`activity.audit`) for every change.
3. **Actor from the session.** Drop the `by` argument from the service functions; the server knows who is calling.
4. **Customer access.** The wireframes scope candidates and dashboard data by role and customer. No such model exists yet.

## Functions, in suggested build order

### 1. Job descriptions (done: `backend/app/jds.py`)
Left to do: customer master, keeping the original uploaded file, and protection against two people editing one JD (last save wins).

### 2. Resumes (done: `backend/app/resumes.py`, `resume_parse.py`)
Uploaded per job and parsed. Left for later: our own searchable library (not used yet), merging duplicates across jobs, deleting a
resume (retention), and a separate worker process before the API runs more than once.

### 3. Matching (done: `backend/app/matching.py`, `scoring.py`)
Left: editable weights on screen, relevant (not total) experience, paging for very large jobs. The table below is the original ask.
| Function | Backend needs |
|---|---|
| `runMatching` | Scoring job; configurable, versioned weights |
| `listScoredJds`, `listMatches` | Pagination; the ranking page filters and sorts in the browser |
| `getMatch` | Category scores and evidence snippets tied to the source text |

### 4. Validation
| Function | Backend needs |
|---|---|
| `listIssues` | Issue detection (dates, experience, summary) |
| `resolveIssue`, `assignFollowUp` | Resolution history with user and time; assignee picked from the team |

### 5. Optimization
| Function | Backend needs |
|---|---|
| `createResume`, `listResumes`, `getResume` | Resume documents per candidate and JD |
| `saveResume` | New version on every save; withdraw pending or approved submissions; verify source facts on the server |
| `regenerateSection` | AI rewriting limited to verified facts; the mock ignores the instruction |
| `submitForApproval` | Block on open factual issues; freeze the version and compute a real checksum |

### 6. Approvals
| Function | Backend needs |
|---|---|
| `listSubmissions`, `getSubmission` | Show the submitted version, not the latest; assigned manager or delegate |
| `decideSubmission` | Capability check, mandatory comments, audit, notify the recruiter |

### 7. Documents
| Function | Backend needs |
|---|---|
| `listDocuments`, `getDocument` | File name from customer, title, candidate, experience; handle duplicates |
| `generatePdf` | DOCX to PDF from the approved version only, store, notify, retry on failure |
| Download (button only) | Add a function; log access and downloads |

### 8. Dashboard and analytics
| Function | Backend needs |
|---|---|
| `getDashboard` | Real counts from completed events, scoped by permission; filters should apply to the KPIs too (they only filter recent activity now); work queue from assigned tasks |
| `getAnalytics` | Not designed yet |

Template list (`TEMPLATES`) and upload limits (`UPLOAD_TYPES`, `MAX_UPLOAD_BYTES`) are constants in the service file and
should come from configuration. Shortlist and metrics CSV files are built in the browser from what is on screen.

## Open questions from the wireframes

- Score weights: 88.75% is not the plain average of the six categories (86.67%), and no weights are given.
- Where does Reject lead: closed, or back to the recruiter? The mock returns it to the recruiter.
- Who is the assigned manager for a submission? Today any manager can decide.
- The deck shows Rahul Sharma with 8.2 years on the repository screen and 8.1 elsewhere. The app uses 8.1.
