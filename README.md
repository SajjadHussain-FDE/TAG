# TAG

IntelliTalent AI: recruitment from job description to approved resume PDF. Companies, people, sign-in, job descriptions, resume upload, parsing and ranking, the platform dashboard
and mailbox connections are real. The other product screens are a UI skeleton on **mock data**: no PDF generation yet.
Screens follow `docs/wireframes.pdf`; `docs/BACKEND_TODO.md` lists what each one needs from the backend.
The previous application is at the git tag `pre-pivot`.

Stack: FastAPI + MongoDB (PyMongo async) · Vite + React + shadcn/ui + Tailwind.

## Run

```bash
# 1. MongoDB
docker compose up -d mongo

# 2. Backend (Python 3.12)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
cp .env.example .env                              # then set JWT_SECRET (see Security below)
.venv\Scripts\python run.py                       # dev: localhost + auto-reload (set ENVIRONMENT=production in .env for 0.0.0.0, no reload)

# 3. Frontend
cd frontend
npm install
npm run dev                                       # http://localhost:5173
```

Every record belongs to a tenant. Create your first company and its admin with the platform CLI, open the invite link, set a password, sign in:

```bash
cd backend
.venv\Scripts\python -m scripts.platform_admin create-tenant --name "Acme" --admin-email boss@acme.com
# prints a single-use invite token -> open http://localhost:5173/accept-invite?token=<token>
```

## Job descriptions

Paste a JD or upload a PDF, DOCX or TXT file and **Extract requirements** fills role domain, skills, experience, certifications and
qualification, plus Naukri search text to copy. Set `OPENROUTER_API_KEY` (and optionally `LLM_MODEL`) in `backend/.env`.
**The JD text is sent to OpenRouter and its model provider, including any client names in it.** Anything the model cannot back with the
JD's own words is left blank or only suggested; a person still has to review it. Scanned PDFs, legacy `.doc` and text inside Word
text boxes are not read: paste those. The uploaded file itself is not kept, only its text and name.

## Resumes

Pick a job, then upload PDF, DOCX or TXT files, a ZIP of them, or an Excel/CSV sheet (one candidate per row). Each is read in the
background into skills, work history, education and projects, with warnings for overlapping dates, mismatched experience and missing
details. The original file is kept. There is no search across resumes yet: they are listed per job.

**Email addresses, phone numbers and profile links are removed before the text goes to OpenRouter. Names and everything else in the
resume are sent.** Scanned PDF pages are read on this server (no outside OCR service). Legacy `.doc` files are not read. Anything the
model cannot back with the resume's own words is left out, but a person should still check the result. Parsing runs inside the API
process, so run **one** backend process.

## Matching

Resumes uploaded for an **Active** job are ranked automatically after parsing (and when a job becomes Active). The AI only says, for
each requirement, met / partial / not evidenced, and quotes the resume; a quote that is not in the resume does not count. All numbers
are computed in `backend/app/scoring.py`: skills 40, experience 20, responsibilities 15, domain 10, education 10, certifications 5,
with anything the job does not ask for left out. Candidates with every must-have are listed first. Experience is **total** years, not
only years relevant to the role. Editing a job marks results out of date until **Rank again**. Scores are advice, not decisions.

## Multitenancy

Each company (tenant) only ever sees its own data. Users belong to a company through a **membership** with a role:
`tenant_admin` (manages the team), `manager` or `recruiter`. In the product screens only a `manager` sees Approve / Request changes / Reject (hidden buttons only, until
the backend enforces it).

- **The tenant is never sent by the client.** The login token carries only a user id and a membership id; the server re-loads that
  membership on every request, so deactivating a user or suspending a company takes effect immediately.
- **One enforcement point:** `backend/app/repo.py`. It filters every query and stamps every insert with the current tenant, and
  raises (HTTP 401) if there is none. Nothing else may touch the database (a test enforces this).
- **Another company's ids are simply "not found" (404).**
- **Platform administration** is the CLI above or the operator dashboard below, never a tenant API.
- Routes check capabilities (`app/permissions.py`), not role names. Background jobs must run inside `with repo.tenant_context(tenant_id): ...`.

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
Tenant Admin, see each company's status and member counts, re-send the first admin's invite while the company has no active admin yet,
and suspend or resume a company. The admin you invite
then signs in on the normal app and invites their own team. Operators see **metadata only** (names, statuses, counts), never a company's
data, and there is no "log in as". For the same reason an operator cannot re-send invites for a company that already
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

## Mailboxes

Each member can connect their own Gmail or Microsoft 365 mailbox (at `/mailboxes`; it is not in the menu at the moment). Tokens are encrypted with `MAILBOX_TOKEN_KEY`
(`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Only the owner changes how it is used; an admin
can see that it exists and disconnect it. Removing or deactivating a member does **not** disconnect their mailbox.

`app/mail.py` can send as the owner and fetch new mail from a given list of sender addresses. **Nothing in the application calls either yet**, so
no mail is sent or read; the new application decides when to.

Setup (redirect URI for both providers: `<PUBLIC_BASE_URL>/mailbox-callback`; ids and secrets go in the same `GOOGLE_CLIENT_*` / `MICROSOFT_CLIENT_*` variables SSO uses):
- *Google* (Cloud Console): enable the **Gmail API**; consent screen scopes `openid`, `email`, `gmail.readonly`, `gmail.send`; add test users while the app is in *Testing*
  (refresh tokens then expire after 7 days). The two Gmail scopes are *restricted*: production use needs Google's app verification.
- *Microsoft* (Entra > App registrations): multitenant, work/school; API permissions, Microsoft Graph, *Delegated*: `Mail.Read`, `Mail.Send`, `User.Read`, `offline_access`.

Real Gmail and Microsoft round trips are untested (no credentials here; tests use a fake provider).

## Tests

```bash
docker compose up -d mongo                 # tests use a throwaway database on LOCAL mongo and refuse remote hosts
cd backend
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```
