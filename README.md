# SupportFlow AI

An AI-assisted customer support platform. Customers raise tickets, a LangGraph workflow drafts a policy-grounded reply with Google Gemini, and a human support agent reviews and approves it before the customer sees anything.

**Live demo:** [supportflow-ui.onrailway.com]((https://supportflow-ai-production-98b66335.up.railway.app/))
(Free hosting sleeps when idle, so the first visit can take up to a minute. Demo data resets when the server restarts.)

<!-- Add screenshots here once you have them, for example:
![Customer portal](docs/screenshots/customer-portal.png)
![Agent queue with AI draft](docs/screenshots/agent-review.png)
-->

## What it does

- **Customers** register, raise tickets, follow their status and chat on the ticket.
- **The AI workflow** classifies the ticket, looks up the customer's ticket history and the relevant support policy, drafts a reply with Gemini, and checks that draft against safety rules before anyone can use it.
- **Agents** work from a queue: review the AI draft, edit it, approve or reject it, assign tickets, leave internal notes.
- **Admins** manage accounts and roles.
- **Sensitive tickets** (suspected account compromise, billing disputes, outages) are flagged and escalated to a person.
- **Every important action** is recorded in an audit log.

## Human approval

By default **no AI text reaches a customer until an agent approves it.** An optional switch, `AUTO_SEND_AI_REPLY=true`, lets the AI answer calm, non-escalated tickets straight away. Even then, it only sends a reply that really came from Gemini and passed validation. Escalated tickets and fallback template drafts are always held for a human.

## Architecture

```
Streamlit UI ──HTTP + JWT──▶ FastAPI ──▶ SQLite
 (app.py)                    (main.py)   users · tickets · comments · audit_logs
                                │
                                ▼
                       LangGraph workflow (ai_service.py)

          ┌─ load_customer  (ticket history from the DB) ─┐
 START ───┤                                                ├─▶ draft_reply ─▶ validate_reply ─▶ done
          └─ retrieve_policy (support policy lookup) ──────┘        ▲               │
                                                                    └── retry ──────┤ (max 2 drafts)
                                                                                    └─▶ give_up ─▶ template draft
```

| Part | Role |
|---|---|
| `app.py` | Streamlit UI for customers, agents and admins |
| `main.py` | FastAPI app: auth, roles, tickets, approval workflow, comments, audit |
| `ai_service.py` | LangGraph workflow, Gemini call, reply validation |
| `llm_guard.py` | Quota protection: cooldown after a 429, per-minute cap, retries (standard library only) |
| `customer_tools.py` | Customer-history lookup used by the workflow |
| `knowledge_base.py` | Support policies and retrieval (simple lookup by default, Chroma optional) |
| `database.py`, `seed.py` | SQLite schema and migrations, optional demo data |
| `auth.py` | Argon2/bcrypt password hashing and JWT tokens |

## Reliability and cost control

The project is built to run on free tiers, so the AI is treated as something that can fail.

- **Quota protection:** after a Gemini `429`, AI calls pause for 60 s, doubling on each repeat up to one hour. A per-minute cap (default 5) stops the app from running into the limit by itself. Tickets still work while the AI is paused, using a template draft that an agent can edit.
- **Retries:** timeouts and 5xx errors get one retry with a short backoff. Quota errors are never retried.
- **Reply validation:** drafts that ask for passwords or codes, promise refunds, contain links, leave placeholders or have a subject line are rejected, regenerated once with feedback, and replaced by a template if they fail again.
- **Typed failure reasons** (`quota_exceeded`, `timeout`, `network_error`, `provider_error`, `not_configured`, `empty_response`, `validation_failed`) are stored on each ticket so agents can see why a draft is missing.
- **Safe concurrency:** approve and reject re-check the ticket status inside the database update, so two agents cannot both send a reply. SQLite runs in WAL mode with a busy timeout.

## What is real and what is optional

| | Local | Deployed demo |
|---|---|---|
| FastAPI, Streamlit, SQLite, JWT roles, audit log | Yes | Yes |
| LangGraph workflow, validation, retries, quota guard | Yes | Yes |
| Gemini drafts | With your key | With the project's key (free-tier limits) |
| Policy retrieval | Simple lookup | Simple lookup |
| Vector RAG (Chroma + local embeddings) | Optional, needs about 2 GB | Not enabled (free hosts have 512 MB) |
| LangSmith tracing | Optional | Off |
| Data persistence | Yes (local file) | **No.** Free hosting has no persistent disk, so data resets on restart |

## Run it locally

```bash
git clone https://github.com/Anjanpmanoj/supportflow-ai
cd supportflow-ai
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env               # then fill in the two required values
python -c "import secrets; print(secrets.token_urlsafe(48))"   # use as JWT_SECRET_KEY
# GEMINI_API_KEY: create one in Google AI Studio (optional: without it, drafts use the template)

# Terminal 1: API
python -m uvicorn main:app --reload
# Terminal 2: UI
python -m streamlit run app.py
```

Open http://localhost:8501. Public sign-up creates customers. To get an agent or admin, set `ADMIN_USERNAME`, `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env` (created on startup), or run `python create_admin.py YOUR_USERNAME`. Set `SEED_DEMO_DATA=true` and `DEMO_PASSWORD` for sample tickets.

Check your Gemini key and model with `python check_gemini.py`.

### Optional: vector search

```bash
pip install -r requirements-vector.txt
# in .env:
KNOWLEDGE_BASE=vector
```

### Tests

```bash
python -m pytest -v
```

The tests use a temporary database and a fake Gemini, so they never call the real API.

## Configuration

See `.env.example` for every setting. The important ones:

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET_KEY` | required | Signs login tokens |
| `GEMINI_API_KEY` | none | Without it, drafts use the template |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Copy the exact ID from AI Studio; free-tier model names change |
| `GEMINI_MAX_CALLS_PER_MINUTE` | `5` | Own cap to stay under the free tier (0 = off) |
| `GEMINI_QUOTA_COOLDOWN_SECONDS` | `60` | Pause after a 429 (doubles on repeat) |
| `GEMINI_RETRIES` | `1` | Retries for temporary errors only |
| `AUTO_SEND_AI_REPLY` | `false` | Let the AI answer calm tickets without approval |
| `KNOWLEDGE_BASE` | `simple` | `vector` for Chroma (local only) |
| `DATABASE_PATH` | `supportflow.db` | Where SQLite stores data |

## Deployment

**Current setup (`render.yaml`):** two free Render web services, `supportflow-api` (FastAPI) and `supportflow-ui` (Streamlit), created from one Blueprint.

**Single-service option (recommended for a demo):** `run_all.py` starts both processes in one container, with Streamlit on the public port and FastAPI on localhost.

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements-render.txt` |
| Start command | `python run_all.py` |
| Health check path | `/_stcore/health` |
| Environment | same variables as the API service (no `SUPPORTFLOW_API_URL` needed) |

One service means one cold start instead of two, and one service drawing on the 750 free instance hours per month instead of two.

**Free-hosting limits to know about:**

- Render free services spin down after 15 minutes without traffic, and the first request afterwards takes about a minute. The UI shows a "waking up" message instead of an error.
- The filesystem is ephemeral: SQLite data is lost whenever the service restarts or spins down. Set `SEED_DEMO_DATA=true` so the demo always starts with sample tickets and demo accounts.
- `.github/workflows/keep-warm.yml` pings the demo every 10 minutes during the day (IST). Add a repository variable `DEMO_URL` to use it.

**Keeping real data:** use a persistent disk (paid on Render), a volume on another host, or move to a hosted Postgres. The SQL is plain, but it uses SQLite syntax, so a move to Postgres needs the queries reviewed.

## API overview

Every endpoint except `/`, `/health`, `/auth/register` and `/auth/login` needs `Authorization: Bearer <token>`. Interactive docs are at `/docs` on the API.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Tickets | `POST /tickets`, `GET /tickets`, `GET /tickets/{id}` |
| Review (staff) | `PATCH /tickets/{id}/draft`, `POST /tickets/{id}/approve`, `POST /tickets/{id}/reject`, `POST /tickets/{id}/reply` |
| Status | `POST /tickets/{id}/status` (`start`, `resolve`, `close`, `reopen`, `human`), `POST /tickets/{id}/assign` |
| Conversation | `GET/POST /tickets/{id}/comments`, `GET /tickets/{id}/audit` |
| Admin | `GET/POST /admin/users`, `PATCH /admin/users/{id}/role`, `GET /staff` |

Customers asking for someone else's ticket get `404`, so ticket IDs cannot be probed.

## Known limitations

- Ticket classification and escalation use keyword rules, so unusual wording can be misfiled.
- The live demo uses simple policy lookup, not vector search.
- Reply validation is rule-based (regular expressions), not a second model.
- Quota counters live in memory and assume one backend worker.
- No login rate limiting, password reset, email verification or notifications yet.
- Demo data is not persistent on free hosting.

## Tech stack

Python, FastAPI, Streamlit, SQLite, LangChain, LangGraph, Google Gemini, PyJWT, pytest. Optional: ChromaDB, HuggingFace embeddings, LangSmith.
