# SupportFlow AI: Project Study Guide

For interview preparation. Read it once end to end, then use the Q&A in section 15 for practice. Everything here describes what the code actually does. Where something is limited or optional, it says so.

---

## 1. Explain it in 1 minute

> SupportFlow AI is a customer support ticketing system with an AI assistant. A customer raises a ticket, and a LangGraph workflow classifies it, looks up the customer's ticket history and the relevant support policy, and asks Gemini to draft a reply. The draft is then checked by rule-based validation: no password requests, no refund promises, no invented links. If it fails, the model gets one chance to fix it, and after that we fall back to a template. By default a human agent reviews and approves every draft before the customer sees it, and sensitive tickets like possible account compromise or billing disputes are escalated. The backend is FastAPI with SQLite and JWT roles, the UI is Streamlit, and it's deployed on Render's free tier. I designed it to degrade safely: if Gemini hits its free-tier quota, tickets still work with a template draft.

## 2. Explain it in 3 minutes

> **The problem.** Support teams spend a lot of time writing similar replies, but an AI reply that promises a refund or asks for a password is worse than no reply. So I wanted AI assistance with a human in control.
>
> **The flow.** A customer signs in and submits a ticket. The FastAPI backend classifies it by keyword rules into billing, account access, technical or other, and checks for escalation phrases like "hacked" or "charged twice". Then it runs a LangGraph workflow. Two nodes run in parallel: one looks up the customer's recent tickets from the database, the other retrieves the matching support policy. Their results feed a drafting node that calls Gemini through LangChain with a prompt containing the policy, the customer history and strict rules. The draft goes to a validation node with regex checks. If it fails, a conditional edge sends it back to the drafting node with the reasons, up to two attempts. If it still fails, the workflow gives up and the ticket gets a standard template instead.
>
> **Human in the loop.** The ticket is saved as "received" and shows up in the agents' queue with the AI draft. An agent can edit it, approve it, or reject it. Only approval puts the reply into the customer's conversation. There's an optional auto-reply setting for calm, non-escalated tickets, but it's off by default, and escalated tickets or template drafts are never auto-sent.
>
> **Reliability.** Since I'm on Gemini's free tier, I treated the AI as something that fails. I stop calling Gemini for a while after a rate-limit error, with the pause doubling on repeats, I cap my own calls per minute, and I retry only temporary errors like timeouts. Each failure type is stored on the ticket so agents can see why a draft is missing.
>
> **The rest.** Auth is JWT with three roles, enforced on the server. Every important action is written to an audit log. SQLite is the database. The UI is Streamlit, talking to the API over HTTP. About 80 pytest cases run offline with a fake Gemini. It's deployed on Render's free tier, which means cold starts and no persistent disk, so the demo reseeds sample data on startup.
>
> **What I'd do next.** Move classification to something smarter than keywords, turn on vector retrieval with a hosted store, move to Postgres for real persistence, and add an evaluation set to measure draft quality.

---

## 3. What works where (be precise about this)

| Feature | Local | Live demo | Notes |
|---|---|---|---|
| FastAPI + Streamlit + SQLite | Yes | Yes | |
| JWT auth, three roles, audit log | Yes | Yes | |
| LangGraph workflow with validation and retry | Yes | Yes | |
| Gemini drafts | With a key | With the project's key | Free-tier limits apply |
| Quota guard, retries, fallback template | Yes | Yes | In-memory, one worker |
| Policy retrieval: **simple** lookup | Yes (default) | Yes | Matches by category, then word overlap |
| Policy retrieval: **vector** (Chroma + MiniLM embeddings) | Optional | **No** | Needs about 2 GB; free host has 512 MB |
| LangSmith tracing | Optional | Off | Traces contain customer text, so off by default |
| Data persistence | Yes | **No** | Free Render disk is ephemeral |
| Auto-send of AI replies | Optional | Off | `AUTO_SEND_AI_REPLY=false` |

**Say this out loud if asked about RAG:** "The retrieval layer supports two modes. The deployed demo uses a lightweight lookup because the free host can't hold the embedding model. The vector mode with Chroma and sentence-transformer embeddings is implemented and works locally."

**Don't say:** that the live demo uses vector search, that the AI needs no human approval, that the system is production-ready, or that data persists on the demo.

---

## 4. Architecture

```
┌──────────────┐   HTTPS (JSON + Bearer JWT)   ┌───────────────┐        ┌────────────┐
│ Streamlit UI │ ────────────────────────────▶ │ FastAPI API   │ ─────▶ │  SQLite    │
│   app.py     │ ◀──────────────────────────── │   main.py     │        │ 4 tables   │
└──────────────┘                               └──────┬────────┘        └────────────┘
                                                      │ generate_support_response()
                                                      ▼
                                          ┌────────────────────────┐
                                          │ LangGraph  ai_service  │
                                          │  ├ load_customer  ─────┼──▶ customer_tools.py ─▶ SQLite
                                          │  ├ retrieve_policy ────┼──▶ knowledge_base.py
                                          │  ├ draft_reply ────────┼──▶ llm_guard.py ─▶ Gemini
                                          │  ├ validate_reply      │
                                          │  └ give_up             │
                                          └────────────────────────┘
```

**Files, in the order you'd explain them:**

| File | Responsibility |
|---|---|
| `app.py` | Streamlit UI: login, customer portal, staff queue and review screen, admin team page |
| `main.py` | API: auth, roles, ticket creation, classification and escalation rules, approval workflow, comments, audit |
| `ai_service.py` | The LangGraph graph, the prompt, the Gemini client, reply validation, error classification |
| `llm_guard.py` | Quota guard (cooldown + per-minute cap) and retry helper. Standard library only |
| `customer_tools.py` | Looks up a customer's ticket history. Returns only structured fields, never old message text |
| `knowledge_base.py` | The four support policies and retrieval (simple or Chroma) |
| `database.py` | Connection, schema, in-place migrations |
| `auth.py` | Password hashing and JWT create/decode |
| `seed.py` | First admin and demo data from environment variables |
| `run_all.py` | Starts API and UI together for a one-service deployment |
| `og/` | Old copy of the project. Not used. Safe to delete |

---

## 5. Frontend and backend communication

- The Streamlit app never touches the database. Everything goes through the API.
- `app.py` has one helper, `api(method, path, payload)`. It builds the URL from `SUPPORTFLOW_API_URL`, adds `Authorization: Bearer <token>` from `st.session_state`, and returns `(ok, data_or_message)`.
- After login the token is stored in `st.session_state`. **Refreshing the browser signs you out**, because the session state is lost. This is a known limitation. A cookie would fix it.
- On a `401` the UI signs the user out with "session expired".
- Ticket creation uses a 90-second timeout because it waits for Gemini (the model call itself times out at 20 seconds).
- On the login screen, `wait_for_backend()` polls `/health` for up to 75 seconds and shows a "waking up" message, so a sleeping free-tier backend doesn't look like an error.
- Timestamps are stored in UTC and displayed in IST by the UI.

---

## 6. The ticket creation flow, step by step (`POST /tickets`)

1. `get_current_user` decodes the JWT and loads the user from the database. The role is read from the database on every request, so a role change takes effect immediately.
2. Customer name: staff must supply it; customers default to their username.
3. `classify_ticket()`: keyword lists give `billing`, `account_access`, `technical` or `other`.
4. `assess_escalation()`: phrases like "hacked", "charged twice", "refund", "production is down" set priority and `escalated=True` with a reason.
5. `generate_support_response()` runs the LangGraph workflow (section 7).
6. If there's no usable draft, `create_draft()` supplies a category-specific template, and the real failure reason is kept in `generation_status`.
7. Decide status: `received` (held for a human) unless auto-send is enabled **and** the draft is real Gemini output **and** the ticket isn't escalated, in which case `ai_replied`.
8. Insert the ticket, auto-assign it to the agent with the fewest open tickets, write audit entries. If auto-sent, add the AI reply to the conversation.
9. The response is shaped by role: customers get a reduced view with no draft, policy, priority or escalation flags.

---

## 7. The LangGraph workflow

**State** (`SupportState`, a `TypedDict`): inputs (name, message, category, policy, user id) plus fields the nodes fill in (`customer_context`, `policy_context`, `draft`, `attempts`, `issues`, `status`, `error_message`).

**Nodes**

| Node | Type | What it does |
|---|---|---|
| `load_customer` | Tool node | Queries the DB for account age and recent tickets (ref, category, status, date only). Failure returns "no history" instead of crashing |
| `retrieve_policy` | Retrieval node | Finds the most relevant policy (k=1). Failure returns "no additional policies" |
| `draft_reply` | LLM node | Builds the prompt, calls Gemini through the quota guard, handles errors, adds feedback on retry |
| `validate_reply` | Check node | Runs `check_reply()` and records issues |
| `give_up` | Terminal node | After the last failed validation, clears the draft and sets `validation_failed` |

**Edges**

- `START → load_customer` and `START → retrieve_policy` run **in parallel**, and both must finish before `draft_reply` starts (a fan-in edge).
- `draft_reply →` conditional: if drafting succeeded go to `validate_reply`, otherwise end (the error status is already set).
- `validate_reply →` conditional: success ends; failure goes back to `draft_reply` if attempts are left (`MAX_DRAFT_ATTEMPTS = 2`), otherwise to `give_up`.

**Why a graph and not just a function?** The retry loop, the parallel lookups and the different exit paths are a graph. Writing them as nested ifs is possible, but the graph makes each step testable and shows up as a named run in LangSmith when tracing is on.

**Honest framing of "tool calling":** `load_customer` is a tool-style node that my graph always runs. The model does not decide when to call tools. If asked, say: "The workflow calls a customer-lookup tool as a graph node. I didn't use model-driven function calling."

**Prompt safety choices**

- The customer history block contains only server-controlled fields. Old customer messages are deliberately left out, so untrusted text from earlier tickets can't be injected into the prompt.
- The system prompt forbids inventing order statuses, refunds, tracking links or dates, and forbids asking for passwords or codes.

---

## 8. Reply validation (`check_reply`)

Regex-based rules that a draft must pass:

| Rule | Why |
|---|---|
| Length between 20 and 2000 characters | Not useless, not rambling |
| No request for a password, PIN, OTP or code (unless negated, such as "never share your password") | Account safety |
| No refund promises ("we will refund you", "your refund has been approved") | Eligibility isn't confirmed by the AI |
| No links | The model can't be trusted to produce real URLs |
| No unfilled placeholders like `[Name]` or `{{x}}` | Common LLM failure |
| No subject line | The reply is posted into a chat thread |

**Limitation:** these are patterns, not understanding. A cleverly worded promise could slip through, which is one reason a human still approves by default.

---

## 9. Gemini integration and quota protection

- Client: `ChatGoogleGenerativeAI` from `langchain-google-genai`, temperature 0.3, 20-second timeout, `max_retries=0` (the library's own retries are off because I handle retries myself).
- Model ID comes from `GEMINI_MODEL`, because free-tier model names change over time.
- Without an API key the app still works: drafts use the template and the ticket shows "AI draft unavailable".

**Why quota protection matters.** Gemini's free tier has limits on requests per minute, per day and tokens per minute, applied per project. Google's documentation says [limits are applied per project and the daily quota resets at midnight Pacific](https://ai.google.dev/gemini-api/docs/rate-limits.md.txt), and the exact numbers are shown in AI Studio, so I don't hard-code them.

**What `llm_guard.py` does**

| Mechanism | Behaviour |
|---|---|
| Cooldown after a 429 | Stop calling Gemini for 60 s. Each consecutive 429 doubles the pause, capped at 1 hour. A success resets it. This also copes with the daily limit without hammering the API |
| Per-minute cap | Default 5 calls per minute (`GEMINI_MAX_CALLS_PER_MINUTE`). Over the cap, the call is skipped and the template is used |
| Retries | One retry with a 1 s backoff for timeouts, 5xx and dropped connections. Quota errors and bad requests are **never** retried |
| Every attempt asks the guard | A retry or a validation re-draft also counts against the cap |

When a call is skipped, the ticket records `quota_exceeded` with the message "AI paused to protect the free quota".

**Limitations:** counters are in memory, so they reset on restart and assume one backend worker. The default cap is a conservative guess, not a measured limit, so check your own numbers in AI Studio.

**Things I considered and dropped:** a response cache. A reply addresses the customer by name and includes their ticket history, so identical inputs almost never repeat, and a stale cached reply is worse than a fresh call.

---

## 10. RAG, honestly

**What RAG means here:** retrieve the relevant support policy first, then give it to the model, so the reply is grounded in company rules instead of the model's memory.

**Implementation**

- Four policies (billing, technical, account access, general) live in `knowledge_base.py`.
- **Simple mode (default, used in the deployed demo):** put the policy whose category matches first, rank the rest by word overlap with the message, return the top k. No model, no download, tiny memory.
- **Vector mode (`KNOWLEDGE_BASE=vector`, local):** embed policies with `sentence-transformers/all-MiniLM-L6-v2`, store them in Chroma, and search by similarity. Falls back to simple mode if anything fails.
- The workflow retrieves k=1, and the prompt also contains the category policy.

**Limits to admit:** only four short policies, so retrieval is not a hard problem here. k=1. There's no "nothing relevant found" handling. A real knowledge base would need chunking and evaluation of retrieval quality.

**Why the split?** Vector mode needs roughly 2 GB because of PyTorch and the embedding model. A free host has 512 MB. Keeping both modes lets me demo cheaply and still show the full design locally.

---

## 11. Human approval and ticket statuses

| Status | Meaning |
|---|---|
| `received` | New, waiting for an agent to review the draft |
| `ai_replied` | Only when auto-send is enabled: the AI already answered a calm ticket |
| `in_progress` | An agent is working on it |
| `rejected` | An agent rejected the draft (customers see "in progress") |
| `approved` | A human-approved or human-written reply was sent |
| `resolved`, `closed` | Finished |

- Approve and reject are allowed only from `received` or `in_progress`.
- **Race condition fix:** the status check is repeated inside the `UPDATE ... WHERE status IN (...)` and the row count is checked. Two agents clicking Approve at the same moment can't both post a reply, and the loser gets a `409`.
- Staff can also write their own reply instead of approving the draft.
- Customers can ask for a human on an `ai_replied` ticket, which marks it escalated.
- Customers never see drafts, policy text, priority, escalation flags or generation errors.

**Auto-send rules (when enabled):** AI really wrote the reply, it passed validation, and the ticket is not escalated. Fallback templates and failed generations are always held.

---

## 12. Authentication and authorization

- **Passwords:** hashed with `pwdlib` (Argon2 or bcrypt). Plain passwords are never stored.
- **Tokens:** JWT signed with HS256 using `JWT_SECRET_KEY`; the token carries the user id and expires after 30 minutes. The app refuses to start without the secret.
- **Authentication vs authorization:** `get_current_user` proves who you are. `require_staff` and `require_admin` decide what you can do. The role is read from the database each request.
- **Roles:** customer (own tickets only), agent (the whole queue, drafts, notes), admin (agent powers plus accounts and roles).
- Public sign-up can only create customers, even if the client sends `"role": "admin"`.
- A customer requesting someone else's ticket gets `404` rather than `403`, so ticket IDs can't be probed.

**Not implemented:** login rate limiting, password reset, email verification, refresh tokens. HTTPS comes from the host.

---

## 13. Database (SQLite)

| Table | Key columns |
|---|---|
| `users` | id, username, email, password_hash, role, created_at |
| `tickets` | id, customer_name, message, category, policy_title, policy, draft_response, approved_response, status, priority, escalated, escalation_reason, generation_source, generation_status, generation_error, user_id, assigned_to, timestamps |
| `ticket_comments` | ticket_id, user_id, author_name, author_role, kind (`comment`, `response`, `note`), body |
| `audit_logs` | ticket_id, action, actor, details, created_at |

- `initialize_database()` creates tables and adds missing columns in place, so older databases upgrade safely.
- Each request opens and closes its own connection. The connection uses a 10-second busy timeout and WAL mode to avoid "database is locked" errors when two requests write together.
- **Why SQLite?** Zero setup, perfect for a demo and a small team. **Its limit:** one writer at a time, and on free hosting the file disappears on restart.

---

## 14. API endpoints

See the table in `README.md`. Be ready to explain: `POST /tickets` (section 6), `POST /tickets/{id}/approve`, `POST /tickets/{id}/status` (a small state machine driven by the `STATUS_ACTIONS` table), and the 401/403/404/409/422 status codes used.

---

## 15. Interview questions with short answers

**Project and design**

**Why did you build this?**
To learn how to put an LLM into a real workflow safely. Support replies are a good case because a wrong answer has a cost, so the design has to include validation and human review.

**What was the hardest part?**
Making the AI part fail safely. Models time out, hit quotas, and sometimes produce replies you can't send. I had to decide what happens in each case and make sure the ticket still works.

**Why LangGraph and not a plain function or just LangChain?**
I have parallel lookups, a retry loop and several exit paths. A graph expresses that clearly, each node is testable, and the runs are visible in LangSmith. For a straight line of steps I would just use a function.

**Is it an "agent"?**
Not in the strict sense. It's a fixed workflow with an LLM step inside. The graph decides the path, not the model. I'd call it an LLM workflow with validation and retries.

**How does the model use tools?**
It doesn't choose them. The customer lookup is a graph node that always runs. I didn't use model-driven function calling.

**Why Streamlit and FastAPI separately?**
FastAPI holds the business rules and security, and the UI is only a client. That keeps the rules in one place, makes the API testable without a browser, and lets me replace the UI later.

**Why SQLite?**
It needs no setup and is enough for a demo. I know its limits: one writer at a time, and on free hosting the file isn't persistent. The upgrade path is Postgres.

**AI reliability**

**What happens when Gemini fails?**
The ticket is still created with a template draft, and the failure reason is stored on the ticket. Quota errors pause AI calls for a while, with the pause doubling on repeats, so I don't keep hitting a limit that's already exhausted.

**Why not retry on quota errors?**
A retry just consumes more quota and fails again. I retry timeouts and 5xx errors once, because those are usually temporary.

**How do you stop it from saying something harmful?**
Three layers. The prompt forbids inventing facts and asking for secrets. The validation node blocks password requests, refund promises, links and placeholders. And by default a human approves everything before the customer sees it.

**How do you know the draft quality is good?**
Honestly, I don't have a measured metric yet. I test the rules and the workflow with a fake model. The next step would be a small labelled set of tickets with a rubric for the drafts.

**Can the validation be fooled?**
Yes, it's regex-based. A differently phrased refund promise could pass. That's why human review stays on by default, and why I'd consider a second-model check later.

**What about prompt injection?**
A customer message goes into the prompt, so it's untrusted. I reduce the risk by keeping old customer text out of the prompt, validating output, and keeping a human in the loop. I wouldn't claim that's complete protection.

**RAG**

**Explain RAG in your project.**
Before drafting, the workflow retrieves the relevant support policy and puts it in the prompt, so the model follows company rules. It retrieves one of four policies, so it's a small knowledge base.

**Is the deployed version using a vector database?**
No. The demo uses a lightweight lookup because the free host has 512 MB. Vector mode with Chroma and MiniLM embeddings is implemented and works locally.

**How would you scale the knowledge base?**
Chunk real documents, use a hosted vector store, retrieve several chunks, add a "not found" path, and measure retrieval quality with test questions.

**Backend and security**

**How does authentication work?**
Login checks the Argon2/bcrypt hash and returns a signed JWT that expires in 30 minutes. Each request sends it as a Bearer token, and the server loads the user and checks the role.

**Authentication vs authorization?**
Authentication is proving who you are, which is the JWT. Authorization is what you're allowed to do, which is the role checks and ownership checks.

**Why return 404 instead of 403 for another user's ticket?**
So an attacker can't tell whether a ticket ID exists.

**What was the race condition you fixed?**
Approve checked the status in Python and then updated. Two agents could both pass the check and both post a reply. Now the status check is inside the UPDATE and I check the row count, so only one wins.

**What would you add for production security?**
Login rate limiting, password reset, email verification, HTTPS everywhere, secret rotation, and refresh tokens or cookie-based sessions.

**Deployment**

**How is it deployed and why that way?**
On Render's free tier: a FastAPI service and a Streamlit service, or optionally one combined service. It's free, and good enough for recruiters to try.

**What are the downsides?**
Free services [spin down after 15 minutes idle and take about a minute to wake](https://render.com/docs/free). The filesystem is [ephemeral, so SQLite data is lost on restart or spin-down](https://render.com/docs/free). So the demo reseeds sample data on startup, and the UI shows a "waking up" message.

**Why did you offer a single-service option?**
One service means one cold start instead of two, and Render gives [750 free instance hours per workspace per month](https://render.com/docs/free), so one service is easier to keep within that than two.

**Why not move to Railway?**
Railway's trial is [a one-time $5 for 30 days, then a Free plan with $1 of usage a month](https://docs.railway.com/pricing/free-plan), and free services sleep when idle. So it wouldn't give an always-on demo after the trial. Render stays the permanent home.

**How would you persist data properly?**
A managed Postgres, or a persistent disk or volume on a paid plan. SQLite queries would need a review for Postgres syntax.

**Testing**

**How do you test AI code?**
I replace Gemini with a fake chain that returns scripted replies or raises errors. That lets me test the retry loop, validation, quota pause and fallbacks offline and deterministically, and never spend real quota.

**What do the tests cover?**
About 80 cases: the API (auth, roles, ownership, status transitions, approval, audit), the LangGraph workflow, validation rules, the customer lookup, policy search, and the quota guard.

**What isn't tested?**
Real Gemini responses, the Streamlit UI, and load behaviour.

**Scaling and next steps**

**What breaks first under load?**
Ticket creation, because it waits on Gemini for up to 20 s per call, then SQLite's single writer, then the free-tier quota. The fix is to save the ticket instantly and generate the draft in a background job, move to Postgres and run more workers.

**What would you improve next?**
An evaluation set for draft quality, smarter classification (an embedding or LLM classifier instead of keywords), hosted vector retrieval, Postgres, and cookie-based login so refresh doesn't sign users out.

**What did you learn?**
That the model call is the easy part. Most of the work is deciding what happens around it: validation, failure handling, human review and cost control.

---

## 16. Challenges you can talk about

1. **Free-tier limits.** Quota errors would have silently broken drafts, so I added the guard, typed failure reasons and a template fallback.
2. **Deploying on 512 MB.** Vector search was too heavy, so I made retrieval pluggable and defaulted to a lightweight mode.
3. **Concurrency.** Found the approve race condition and the SQLite locking risk, fixed with conditional updates, WAL and a busy timeout.
4. **Cold starts.** The UI now waits politely for a sleeping backend, and a scheduled ping keeps the demo warm during the day.
5. **Keeping AI honest.** Moved from "AI replies automatically" to "human approves by default", with auto-send as an opt-in for low-risk tickets.

---

## 17. How to describe this on your resume

Suggested wording that matches the code:

> **SupportFlow AI**: LLM-assisted customer support platform. Built a LangGraph workflow (parallel customer-history lookup and policy retrieval, Gemini drafting, rule-based reply validation with automatic retry) with human approval of AI drafts and escalation of sensitive tickets. FastAPI, SQLite, Streamlit, JWT role-based access, audit log, quota-aware error handling, pytest suite. Deployed on Render.

Avoid: "tool calling" (say "customer-lookup tool node"), "vector search" for the live demo, "production-ready", and any accuracy or performance numbers you haven't measured.

---

## 18. Quick local commands

```bash
python -m uvicorn main:app --reload      # API on :8000, docs at /docs
python -m streamlit run app.py           # UI on :8501
python -m pytest -v                      # tests (offline, fake Gemini)
python check_gemini.py                   # one real call to verify key and model
python run_all.py                        # API + UI together (what a one-service host runs)
```

**Troubleshooting**

| Symptom | Likely cause |
|---|---|
| Every draft says "AI draft unavailable" | No `GEMINI_API_KEY`, wrong `GEMINI_MODEL`, or quota. Run `check_gemini.py` |
| Ticket says "AI paused to protect the free quota" | Cooldown or per-minute cap is active; wait a minute |
| Login returns 500 | `JWT_SECRET_KEY` is not set |
| Signed out after refresh | Expected; the token lives in Streamlit session state |
| Demo accounts or tickets vanished | Free host restarted; data is ephemeral. Set `SEED_DEMO_DATA=true` |
| First page load takes a minute | Free service was asleep |
