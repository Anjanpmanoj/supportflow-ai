SupportFlow AI
An AI-assisted customer support platform built with FastAPI, Streamlit, LangGraph, and Google Gemini. Customers can raise and track tickets while AI drafts policy-grounded responses for support agents to review. Optional auto-send is available for non-escalated tickets when enabled.

Live demo (Railway): supportflow-ai-production-98b66335.up.railway.app

Source code: github.com/Anjanpmanoj/supportflow-ai

Backup hosting: Render deployment retained as a fallback. The Railway URL reflects the working deployment reported by the project owner.
<!-- Add screenshots here once you have them, for example:
![Customer portal](docs/screenshots/customer-portal.png)
![Agent queue with AI draft](docs/screenshots/agent-review.png)
-->What it does
- Customers register, raise tickets, follow their status and chat on the ticket.
- The AI workflow classifies the ticket, looks up the customer's ticket history and the relevant support policy, drafts a reply with Gemini, and checks that draft against safety rules before anyone can use it.
- Agents work from a queue: review the AI draft, edit it, approve or reject it, assign tickets, leave internal notes.
- Admins manage accounts and roles.
- Sensitive tickets (suspected account compromise, billing disputes, outages) are flagged and escalated to a person.
- Every important action is recorded in an audit log.
Human approval
By default no AI text reaches a customer until an agent approves it. An optional switch, AUTO_SEND_AI_REPLY=true, lets the AI answer calm, non-escalated tickets straight away. Even then, it only sends a reply that really came from Gemini and passed validation. Escalated tickets and fallback template drafts are always held for a human.
Architecture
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
Part	Role
app.py	Streamlit UI for customers, agents and admins
main.py	FastAPI app: auth, roles, tickets, approval workflow, comments, audit
ai_service.py	LangGraph workflow, Gemini call, reply validation
llm_guard.py	Quota protection: cooldown after a 429, per-minute cap, retries (standard library only)
customer_tools.py	Customer-history lookup used by the workflow
knowledge_base.py	Support policies and retrieval (simple lookup by default, Chroma optional)
database.py, seed.py	SQLite schema and migrations, optional demo data
auth.py	Argon2/bcrypt password hashing and JWT tokens


Reliability and cost control
The project is built to run on free tiers, so the AI is treated as something that can fail.
- Quota protection: after a Gemini 429, AI calls pause for 60 s, doubling on each repeat up to one hour. A per-minute cap (default 5) stops the app from running into the limit by itself. Tickets still work while the AI is paused, using a template draft that an agent can edit.
- Retries: timeouts and 5xx errors get one retry with a short backoff. Quota errors are never retried.
- Reply validation: drafts that ask for passwords or codes, promise refunds, contain links, leave placeholders or have a subject line are rejected, regenerated once with feedback, and replaced by a template if they fail again.
- Typed failure reasons (quota_exceeded, timeout, network_error, provider_error, not_configured, empty_response, validation_failed) are stored on each ticket so agents can see why a draft is missing.
- Safe concurrency: approve and reject re-check the ticket status inside the database update, so two agents cannot both send a reply. SQLite runs in WAL mode with a busy timeout.
What is real and what is optional
	Local	Deployed demo
FastAPI, Streamlit, SQLite, JWT roles, audit log	Yes	Yes
LangGraph workflow, validation, retries, quota guard	Yes	Yes
Gemini drafts	With your key	With the project's key (free-tier limits)
Policy retrieval	Simple lookup	Simple lookup
Vector RAG (Chroma + local embeddings)	Optional, needs about 2 GB	Not enabled (free hosts have 512 MB)
LangSmith tracing	Optional	Off
Data persistence	Yes (local file)	Not guaranteed unless a persistent Railway volume is configured


Run it locally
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
Open http://localhost:8501. Public sign-up creates customers. To get an agent or admin, set ADMIN_USERNAME, ADMIN_EMAIL and ADMIN_PASSWORD in .env (created on startup), or run python create_admin.py YOUR_USERNAME. Set SEED_DEMO_DATA=true and DEMO_PASSWORD for sample tickets.

Check your Gemini key and model with python check_gemini.py.
Optional: vector search
pip install -r requirements-vector.txt
# in .env:
KNOWLEDGE_BASE=vector
Tests
python -m pytest -v
The tests use mocked Gemini responses. Use an isolated temporary database and a test JWT secret when running the full suite; 80 tests passed locally with that setup.
Configuration
See .env.example for every setting. The important ones:
Variable	Default	Purpose
JWT_SECRET_KEY	required	Signs login tokens
GEMINI_API_KEY	none	Without it, drafts use the template
GEMINI_MODEL	Configure explicitly	Use a model ID available to your Google AI Studio project; verify before deployment
GEMINI_MAX_CALLS_PER_MINUTE	5	Own cap to stay under the free tier (0 = off)
GEMINI_QUOTA_COOLDOWN_SECONDS	60	Pause after a 429 (doubles on repeat)
GEMINI_RETRIES	1	Retries for temporary errors only
AUTO_SEND_AI_REPLY	false	Let the AI answer calm tickets without approval
KNOWLEDGE_BASE	simple	vector for Chroma (local only)
DATABASE_PATH	supportflow.db	Where SQLite stores data


Deployment
Railway — current live deployment
The production demo runs FastAPI and Streamlit together in one Railway service using run_all.py:
- Streamlit serves the public web interface on Railway's assigned PORT.
- FastAPI runs on 127.0.0.1:8000 inside the same service.
- Streamlit communicates with FastAPI using SUPPORTFLOW_API_URL=http://127.0.0.1:8000 (automatically set by run_all.py unless overridden).
- SQLite stores users, tickets, comments, and audit logs.
Railway service configuration:
Setting	Value
Repository	Anjanpmanoj/supportflow-ai
Branch	main
Root directory	/
Builder	Railpack
Dependencies	requirements.txt (self-contained for Railway)
Start command	python run_all.py
Python version	RAILPACK_PYTHON_VERSION=3.11
Streamlit health check	/_stcore/health


Set JWT_SECRET_KEY, GEMINI_API_KEY, a verified GEMINI_MODEL, and optional admin credentials in Railway → Service → Variables. Never commit secrets to GitHub.

Database persistence: Railway containers have ephemeral application filesystems. To preserve SQLite between restarts or redeploys, attach a Railway volume and set DATABASE_PATH to an absolute filename inside the volume mount directory (for example, /data/supportflow.db if your volume is mounted at /data). Until a volume is attached and verified, assume demo accounts and tickets may be lost on redeployment. A managed database would be preferable for a larger production system.

Trial limitation: The current Railway deployment uses trial resources. Review available credits and subscription options before relying on the URL as a permanent portfolio link.
Render — fallback deployment
The repository retains render.yaml, which configures separate FastAPI and Streamlit services on Render. The Render deployment can be kept as a fallback; the Railway migration does not require deleting it.

run_all.py may also be used for a combined-service configuration, but that is separate from the existing two-service Render Blueprint.

The repository also contains a scheduled keep-warm.yml GitHub Action designed for the older Render demo. It is not required for the Railway trial, and should not be enabled without considering hosting limits and usage.
API overview
Every endpoint except /, /health, /auth/register and /auth/login needs Authorization: Bearer <token>. Interactive docs are at /docs on the API.
Area	Endpoints
Auth	POST /auth/register, POST /auth/login, GET /auth/me
Tickets	POST /tickets, GET /tickets, GET /tickets/{id}
Review (staff)	PATCH /tickets/{id}/draft, POST /tickets/{id}/approve, POST /tickets/{id}/reject, POST /tickets/{id}/reply
Status	POST /tickets/{id}/status (start, resolve, close, reopen, human), POST /tickets/{id}/assign
Conversation	GET/POST /tickets/{id}/comments, GET /tickets/{id}/audit
Admin	GET/POST /admin/users, PATCH /admin/users/{id}/role, GET /staff


Customers asking for someone else's ticket get 404, so ticket IDs cannot be probed.
Known limitations
- Ticket classification and escalation use keyword rules, so unusual wording can be misfiled.
- The live demo uses simple policy lookup, not vector search.
- Reply validation is rule-based (regular expressions), not a second model.
- Quota counters live in memory and assume one backend worker.
- No login rate limiting, password reset, email verification or notifications yet.
- Railway SQLite data is not persistent unless a volume is mounted and configured; the existing Render free deployment also has ephemeral storage.
- The Railway trial is temporary; maintain a fallback or choose a sustainable long-term hosting plan.
Tech stack
Python, FastAPI, Streamlit, SQLite, LangChain, LangGraph, Google Gemini, PyJWT, pytest. Optional: ChromaDB, HuggingFace embeddings, LangSmith.
