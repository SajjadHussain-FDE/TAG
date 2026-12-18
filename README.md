# TAG v0.5

Recruitment coordination agent. A recruiter (or a simulated candidate reply) sends the agent a request; a
LangGraph agent calls tools that email candidates, schedule/reschedule interviews, chase documents, notify
hiring managers, update statuses and manage onboarding checklists.

**v0.5 simplifications:** email and calendar are simulated (emails land in the Outbox page, interviews are DB
rows), no auth, the agent is stateless per request, times are local wall-clock with no timezones.

Stack: FastAPI + MongoDB (PyMongo async) · LangGraph + OpenRouter · Vite + React + shadcn/ui + Tailwind.

## Run

```bash
# 1. MongoDB
docker compose up -d mongo

# 2. Backend (Python 3.12)
cd backend
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
cp .env.example .env                              # then set OPENROUTER_API_KEY (and LLM_MODEL if you like)
.venv\Scripts\python run.py                       # dev: localhost + auto-reload (set ENVIRONMENT=production in .env for 0.0.0.0, no reload)

# 3. Frontend
cd frontend
npm install
npm run dev                                       # http://localhost:5173
```

The DB is seeded with 3 candidates and 2 hiring managers on first start. Without `OPENROUTER_API_KEY` the app
works but the agent endpoints return 503.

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
