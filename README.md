# TAG v0.5

Recruitment coordination agent. A recruiter (or a simulated candidate reply) sends the agent a request; a
LangGraph agent calls tools that email candidates, schedule/reschedule interviews, chase documents, notify
hiring managers, update statuses and manage onboarding checklists.

**v0.5 simplifications:** email and calendar are simulated (emails land in the Outbox page, interviews are DB
rows), the agent is stateless per request, times are local wall-clock with no timezones.

Stack: FastAPI + MongoDB (PyMongo async) · LangGraph + OpenRouter · Vite + React + shadcn/ui + Tailwind.

## Run

```bash
# 1. MongoDB
docker compose up -d mongo

# 2. Backend (Python 3.12)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
cp .env.example .env                              # then set OPENROUTER_API_KEY and JWT_SECRET (see Security below)
.venv\Scripts\python run.py                       # dev: localhost + auto-reload (set ENVIRONMENT=production in .env for 0.0.0.0, no reload)

# 3. Frontend
cd frontend
npm install
npm run dev                                       # http://localhost:5173
```

There is no auto-seeded data: every record belongs to a tenant. Create your first company and its admin with the
platform CLI (below), open the invite link it prints, set a password, then sign in. Without `OPENROUTER_API_KEY` the app
works but the agent endpoints return 503.

```bash
cd backend
.venv\Scripts\python -m scripts.platform_admin create-tenant --name "Acme" --admin-email boss@acme.com --demo
# prints a single-use invite token -> open http://localhost:5173/accept-invite?token=<token>
```

## Try it

Click **Ask TAG**:
- "Schedule an interview with Priya next Tuesday at 2pm"
- "Move it to Wednesday 11am"
- "Chase Priya for her ID proof"
- "Add onboarding items for Aisha: laptop, badge"

Or open a candidate → Messages → **Simulate candidate reply**: "Can we do Thursday at 3pm instead?"

## Layout

- `backend/app/agent/tools.py` — the agent's tools (all DB writes live here)
- `backend/app/agent/graph.py` — LangGraph: `agent` node ⇄ `tools` node loop
- `backend/app/api.py` — REST routes under `/api`
- `frontend/src/pages`, `frontend/src/components/ChatSheet.tsx` — UI

`LLM_MODEL` defaults to `openai/gpt-oss-20b`; any OpenRouter model with tool-calling works.


## Multitenancy

Each company (tenant) only ever sees its own data. Users belong to a company through a **membership** with a role:
`tenant_admin` (manages the team, sees member activity, plus everything a recruiter can do) or `recruiter`.

- **The tenant is never sent by the client.** The login token carries only a user id and a membership id; the server re-loads that
  membership on every request (so deactivating a user or suspending a company takes effect immediately) and runs the whole
  request, including the AI agent's tool calls, inside that tenant. Anything named `tenant_id` in a request is ignored.
- **One enforcement point:** `backend/app/repo.py`. It filters every query and stamps every insert with the current tenant, and
  raises (HTTP 401) if there is none. Nothing else may touch the database (a test enforces this).
- **Another company's ids are simply "not found" (404)**, including for Tenant Admins managing members.
- **Platform administration is a CLI, not an API**, so no Tenant Admin (or stolen token) can reach it:
  `python -m scripts.platform_admin create-tenant | list-tenants | suspend-tenant | resume-tenant` (run from `backend/`).
- Short per-tenant candidate ids (`c1`, `c2`, ...) are what the agent sees (`ref`); stored ids are globally unique (`t1-c4`).
- List endpoints are paginated: `?limit=` (default 50, max 200) and `?skip=` return `{items, total, limit, skip}`.
  Candidates also accept `status`, `role`, `q`; interviews accept `from`/`to`.
- Background jobs must run inside `with repo.tenant_context(tenant_id): ...`; without it, tenant data access raises.

### Organisation structure and visibility

Each company shapes its own structure; nothing is hardcoded. Four independent things (`app/access.py`, `app/org.py`):
- **Role** (`tenant_admin`, `manager`, `recruiter`): what you may do (`app/permissions.py`). Routes check capabilities, not role names.
- **Reporting lines**: who reports to whom. A member can have several managers. No loops.
- **Teams**: flat groups. A member is in any number of teams; "lead" is a team attribute, not a role.
- **Ownership**: `owner_member_id` on candidates and jobs. Empty = the unassigned pool.

Being a Manager does not need a team, and a recruiter needs neither a team nor a manager. Visibility is **scoped by default**: a recruiter
sees only what they own; a Manager (or admin) also sees their transitive reports' work and that of the members of teams they lead; admins see
everything. Managers and admins also see the unassigned pool so they can assign it. Out-of-scope ids are 404, and the AI agent runs under the same
scope as the person asking. Roles and reporting are separate, so a demoted Manager keeps their reporting rows but their scope shrinks to themselves.
Deactivated members drop out of everyone's scope; reactivating restores it. An admin can switch a company to `open` (everyone sees everything) under **Organisation**.

Restructuring never rewrites history: candidates and jobs point at stable membership ids, structure rows are ended (`active=false`), never deleted,
and every handover is kept in `assignments`. Removing a member returns their work to the unassigned pool.

**Existing data:** candidates created before this have no owner, so they are in the unassigned pool and recruiters will see none of them until an admin
or Manager assigns them (Candidates page, or `POST /api/candidates/bulk-assign`). To keep the old behaviour while you do that, set the policy to `open`.

Jobs are minimal: a JD with an owner, shared with members/teams inside your scope, plus a client-update feed everyone it is shared with can read.
Not built yet: HUB & SPOKE (nested teams), per-company custom roles, un-sharing a job, reassigning a job's owner, placement/time-to-fill metrics.

### Recruitment workflow

The day-to-day flow, all tenant-isolated and filtered by the visibility rules above:

1. A **manager** adds a **client** (and its contacts) on *Clients*, then a **job** with the JD text and/or a JD file, and shares it with
   people or teams (*Jobs*).
2. A **recruiter** sources candidates by hand (Naukri, LinkedIn, referrals; there is no Naukri integration) and adds them against a job
   they were given: profile, source, resume. One candidate is one role; the same email can't be added twice.
3. Each candidate moves through the company's **pipeline stages** (default: Sourced, Screening, Submitted to client, Client approved,
   Interview, Selected, Offer, Joining, Joined, Rejected). Admins edit the list under *Organisation > Pipeline stages*: rename, reorder,
   add, remove (not while candidates are in it). Any stage can follow any other, and each move is logged with from/to.
4. Per candidate: resume, **client feedback**, **interviews** with outcome (pass/fail/hold), **follow-up tasks** and a full **history**
   (stage moves, assignments, feedback, interviews, tasks).
5. Views: *Pipeline* (a board per stage, optionally per job), *Dashboard* (candidates by stage, job progress, pending actions: overdue
   tasks, interviews without an outcome, unassigned candidates) and the workload table (now with open/overdue tasks).

Files (resumes, JDs) live in MongoDB GridFS, tagged with the tenant and re-checked on every read; they are exactly as visible as the
candidate or job they belong to. Uploads are a raw `PUT ...?filename=` body, max 10 MB, pdf/doc/docx/txt/rtf only, served as downloads.
A manager also sees every candidate on a job they own, even if a recruiter outside their reporting line sourced it.

### Security

Set `JWT_SECRET` (a long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`) in `backend/.env`.
With `ENVIRONMENT=development` and no secret, a fixed value from the source code is used, which means **anyone who can read
this repo can mint a login token**. Outside development the app refuses to issue tokens without it.
Not included: login rate limiting/lockout, MFA, real email delivery (invite links are shown to the admin), and **password
reset: there is none**. A user who forgets their password cannot recover it, and re-inviting does not help (an invite never
overwrites an existing password, on purpose). A platform-level `reset-password` command is the natural next step. Sessions live
in `sessionStorage`. Also note an invite for an email that already has an account only needs the invite token to join, so an
admin can add an existing user to their company without that person's consent.

### Single sign-on (Google and Microsoft)

Optional, off until you add keys to `backend/.env`; each provider's button appears on the login and invite pages only when both its id and secret are set. Password login keeps working.

**Invited users only.** SSO never creates a user or a company. It proves who someone is; the normal membership, role, deactivation and suspension rules then decide whether they get in. An identity maps to a user only when:
1. it was already linked (Google `sub`, or Microsoft `tid` + `sub`), whatever email the provider shows now; or
2. the person arrived through an **invite link**, the provider **verifies** their email (same rule as 3), and it equals the invited address; the link then activates the membership and no password is needed. The token alone is not enough: the inviting admin is handed it, and users are global, so without this an admin could hijack a member of another company; or
3. the provider **verified** the email and it matches an existing active user (Google `email_verified`; Microsoft only when the optional `xms_edov` claim is true, because a plain Microsoft `email` can be set by any directory admin).

Otherwise it is refused ("no account"). Microsoft is **work/school accounts from any company**; personal accounts are not supported.

Set up (you do this; I could not and never see the secrets). `PUBLIC_BASE_URL` is where users open the app (`http://localhost:5173` in development; your HTTPS address in production), and the redirect URI is `<PUBLIC_BASE_URL>/api/auth/sso/<google|microsoft>/callback`.
- **Google:** Google Cloud Console, APIs & Services, OAuth consent screen, then Credentials, Create OAuth client ID, type *Web application*, add the Google redirect URI above. Put the id and secret in `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
- **Microsoft:** Entra admin center, App registrations, New registration, supported account types *Accounts in any organizational directory (multitenant)*, Web redirect URI = the Microsoft one above. Certificates & secrets, New client secret. Token configuration, Add optional claim, token type **ID**, tick `email` and `xms_edov`. Put the application (client) id and the secret *value* in `MICROSOFT_CLIENT_ID` / `MICROSOFT_CLIENT_SECRET`.

Limits: no auto-signup, no "link/unlink account" page (first link happens through an invite or a verified email), the 5-minute hand-off token is not single-use, no SAML, no domain-based auto-join. A tenant admin who removes someone loses them immediately on their next request, same as password login. Tested against a fake identity provider only; a real Google/Microsoft round trip needs your keys. The next backend start creates one new index on `users` (identity uniqueness).

### Platform dashboard (onboarding companies)

A separate page, `/platform.html`, for **platform operators** (you and your staff) to onboard companies: create a company with its first
Tenant Admin, see each company's status and counts, re-send the first admin's invite while the company has no active admin yet,
and suspend or resume a company. The admin you invite
then signs in on the normal app and invites their own team. Operators see **metadata only** (names, statuses, counts), never candidates,
messages or documents, and there is no "log in as". For the same reason an operator cannot re-send invites for a company that already
has an active admin: that would hand the operator a working login into it. That company's admin re-invites from their Team page.

It is a separate security domain from the tenant app, by design:
- **Separate accounts** (`operators` collection), never a role on a tenant membership. A Tenant Admin, a tenant token or a bug in the tenant
  app cannot become an operator. Operators are created, reset and disabled **only from the CLI**; no web route can do it (a test pins the
  exact set of platform routes).
- **Password (14+ characters) plus an authenticator-app code**, every time. Codes cannot be replayed. 8 single-use recovery codes are shown
  once at setup. The authenticator secret is encrypted in the database (`PLATFORM_TOTP_KEY`).
- **Lockout:** 5 failed sign-ins lock the account for 15 minutes. Every failure looks the same from outside.
- **Session:** an HttpOnly, SameSite=Strict cookie, 30 minutes, signed with its own `PLATFORM_JWT_SECRET` and audience. The operator is
  re-checked on every request, so `disable-operator` or `reset-operator` ends sessions immediately, and Sign out ends the operator's
  sessions everywhere (a copied cookie stops working too). Platform and tenant tokens are never
  accepted by each other's API.
- **Suspend/resume need a fresh authenticator code** (step-up), even when signed in.
- **Off unless `PLATFORM_ENABLED=true`**: every `/api/platform` route answers 404, and they are not in the API docs. `PLATFORM_ALLOWED_CIDRS`
  restricts it to your office/VPN addresses (others also get 404). Behind a reverse proxy you control, set `PLATFORM_TRUST_PROXY=true` so the
  real client address is used.
- **Append-only audit log** of sign-ins, failures, lockouts and every change, with operator, IP and time (Audit tab).
- The built page carries a strict Content-Security-Policy. State-changing calls require a custom header (CSRF defence).

Turn it on (in `backend/.env`):
```bash
PLATFORM_ENABLED=true
PLATFORM_JWT_SECRET=<python -c "import secrets; print(secrets.token_urlsafe(48))">   # must differ from JWT_SECRET
PLATFORM_TOTP_KEY=<python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
PLATFORM_ALLOWED_CIDRS=                       # e.g. 203.0.113.0/24 in production; empty = any address
```
With the dashboard enabled, the backend refuses to start without these secrets **in every environment**, including
`ENVIRONMENT=development`: there is no built-in fallback, because a development backend can still point at a production database. Keep `PLATFORM_TOTP_KEY` safe:
losing it means every operator must be reset.

Create your operator account, then open the printed link (`/platform.html#enroll=...`), add the key to Google/Microsoft Authenticator,
set a password, and save the recovery codes:
```bash
cd backend
.venv\Scripts\python -m scripts.platform_admin create-operator --email you@yourco.com --name "You"
.venv\Scripts\python -m scripts.platform_admin reset-operator --email you@yourco.com      # lost phone/password (ends sessions)
.venv\Scripts\python -m scripts.platform_admin disable-operator --email someone@yourco.com
.venv\Scripts\python -m scripts.platform_admin list-operators
```

**Production deployment advice:** serve `platform.html` and `/api/platform` on a separate internal hostname reachable only over VPN or an
IP allowlist, send the CSP plus `frame-ancestors 'none'` as real HTTP headers, use HTTPS (the cookie is `Secure` outside development), and
forward `platform_audit` to your log/SIEM system with database permissions that stop it being edited.

Not included yet: hardware security keys (WebAuthn) or SSO for operators (recommended next steps for enterprise), a QR code at setup
(the key is typed in), real email delivery of invites (the link is shown to you to send), operator management in the web page (CLI only),
and request rate limiting beyond the login lockout. Anyone who knows an operator's email and can reach the page can keep that operator
locked out and fill the audit log with failures; the IP allowlist is the mitigation.

### Migrating an existing single-tenant database

The old data has no `tenant_id`, so a new backend pointed at it shows nothing (and nobody can sign in) until it is migrated.
**Do not start the new backend against an un-migrated database you care about**: startup creates indexes (a write).

```bash
cd backend
python -m scripts.backfill_interviewer_id              # optional, run BEFORE migrating (dry run; add --apply)
python -m scripts.migrate_to_tenants                   # DRY RUN: reads only, prints what would change
python -m scripts.migrate_to_tenants --apply --tenant-name "Acme" --admin-email boss@acme.com
```

`--apply` first writes a JSON backup of every collection to `backend/backups/<timestamp>/` (git-ignored; it contains personal
data, so store or delete it deliberately), then stamps `tenant_id` and the candidate `ref`, carries the id counters over,
creates the tenant and its first admin invite, swaps the indexes and verifies the counts. Existing ids never change and it is
safe to re-run. Rehearse on a copy first.

## AI agent (approvals, mailboxes, follow-ups)

The agent **proposes; people approve.** Every email, interview and stage move it wants to make is a row in `agent_actions` (page **Approvals**) and
only runs when the right person approves it. Code: `actions.py` (the gate and audit), `ai.py` (LLM parsing/analysis/outreach/feedback), `mail.py`
(Gmail + Microsoft 365), `inbound.py` (reading mailboxes), `scheduler.py` (background loop), `ai_routes.py` (HTTP).

- **Approval rules.** Emails can only be released by the owner of the sending mailbox (they go out from it); stage changes by the candidate's owner or a manager
  whose scope contains them. An admin (`automation.manage`) may let **templated** outreach / follow-up / reminder / forward emails run without approval
  (*Mailboxes > Automation rules*), but only from a mailbox whose owner ticked "allow rule-based auto-send", within a daily cap. Free-form replies, client
  updates, interviews and stage changes can never auto-run. Editing a proposed email before approving it is logged (before/after).
- **Audit.** `ai_events` is append-only (suggested, edited, approved/auto_approved, executed, failed, parsed, analysed, inbound_matched...), also shown on the candidate timeline. `GET /api/ai/events`.
- **Mailboxes.** Each recruiter connects their own (Gmail/Microsoft OAuth, tokens encrypted with `MAILBOX_TOKEN_KEY`; generate one with
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Only mail arriving after connecting is read, only while "watch" is on, only as
  that member. **It reads only mail from the candidates that member owns:** the provider is asked for exactly those sender addresses (each sender is re-checked before any body or attachment is fetched), no candidates means no request at all, and every sync logs counts only (`mailbox_sync`). This is enforced by TAG's code, not by the Google/Microsoft permission (neither offers one narrower than "read the mailbox"). A candidate writing from a different address is ignored. Admins see that a mailbox exists and can disconnect it, never its mail.
  **Set up** (you do this; secrets never pass through the repo). Redirect URI for both providers: `<PUBLIC_BASE_URL>/mailbox-callback` (locally `http://localhost:5173/mailbox-callback`).
  Put the ids and secrets in `backend/.env` (`GOOGLE_CLIENT_ID/SECRET`, `MICROSOFT_CLIENT_ID/SECRET`, the same variables SSO uses) and restart. The *Mailboxes* page greys out a button whose keys are missing and says why.
  - *Google* (Cloud Console): enable the **Gmail API**; OAuth consent screen with scopes `openid`, `email`, `gmail.readonly`, `gmail.send`; while the app is in *Testing*, add each recruiter as a **test user**
    (they see an "unverified app" warning, and Google expires refresh tokens after 7 days, so reconnect weekly until the app is verified or is Internal to your Workspace); Credentials > OAuth client ID > Web application > the redirect URI.
    The two Gmail scopes are *restricted*: production use needs Google's app verification.
  - *Microsoft* (Entra > App registrations): account type **multitenant, work/school** (personal Outlook.com accounts are refused by design); Web redirect URI as above; API permissions, Microsoft Graph, *Delegated*:
    `Mail.Read`, `Mail.Send`, `User.Read`, `offline_access`; create a client secret and use its **value**. If a company blocks user consent, its tenant admin grants it once.
  - Then *Mailboxes > Connect*, approve in the provider's window, and use **Sync now** to test without waiting for the minute loop.
- **Inbound.** A reply is matched by its sender address against the candidates the mailbox owner owns. It is stored, attachments are saved (resume attached / documents ticked), the
  profile is updated (notice period, CTC, location, slots), the recruiter is notified, and approval-gated proposals are created (forward to the owner's managers with the resume, stage move, a drafted reply).
  Email text only goes to a tool-less extraction call, never to the chat agent.
- **Follow-ups and reminders.** Unanswered outreach is chased after `followup_after_hours` (default 48) up to `max_followups` (2); a reply stops it. Interviews in the next 24h get a reminder email proposal and a notification.
- **Client feedback.** `POST /api/candidates/{id}/client-feedback` (or the agent or the UI; client replies are not read from mailboxes) records it, notifies the owner and queues a fixed-wording candidate update plus the stage move.
- **Templates.** Defaults ship in code; `PUT /api/ai/templates/{key}` (admin/manager) overrides one. Rules only ever send templates.
- Background loop is in-process (`SCHEDULER_ENABLED`, `SCHEDULER_INTERVAL_SECONDS`); claims make a second instance safe. Needs `OPENROUTER_API_KEY` for parsing/analysis/extraction; without it mail is still stored.

Interview emails carry a calendar invite (`interview.ics`, floating wall-clock time; a reschedule reuses the same event id so calendars move it). Uploading a resume or JD (or creating a job with JD text) parses it right away, best effort: no model or an unreadable file never fails the upload. Templates are edited under *Mailboxes > Email templates*; the candidate page has an *AI assistant* card (analyse fit, parse resume, draft outreach).

Not built / known limits: real Gmail and Microsoft round trips are untested (no credentials here; tests use a fake provider and a scripted LLM); mail is polled (about a minute of delay), not pushed,
because push needs a public webhook URL and provider subscriptions that renew; the invite is an email attachment, not an event written to the recruiter's Google/Outlook calendar; legacy `.doc` is stored but not parsed
(no reliable pure-Python reader; save as docx/pdf); an `executing` action left by a crash is never retried (check the mailbox's Sent folder).

## Tests

```bash
docker compose up -d mongo                 # tests use a throwaway database on LOCAL mongo and refuse remote hosts
cd backend
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

They cover repo scoping, login/tokens/invites, the Tenant Admin API, every route attacked with another tenant's ids, a scripted
"hostile" LLM driven through the real LangGraph loop, pagination, the migration and the CLIs.
