# DisputeIQ

**DisputeIQ** helps online sellers respond to chargebacks. It collects order and delivery evidence, recalls similar past cases and bank-level shifts via **Hindsight**, computes all-time and recent win-rate windows in code, recommends `fight` or `accept` using **Groq** (`openai/gpt-oss-120b`), drafts a grounded response for human approval, and learns from every outcome—automatically adapting when a previously winning approach starts losing at an issuing bank.

> **Simulation Notice:** All orders, customers, issuing banks (`DeccanTrust Bank`, `SahyadriPay Bank`, `KaveriFin Bank`), INR amounts, and chargeback outcomes in DisputeIQ are **simulated** for demonstration and evaluation. Nothing is transmitted to any real bank or card network.

## Live Demo

- **Web App (Vercel):** https://frontend-ten-alpha-33.vercel.app
- **API Health (Render + Neon):** https://disputeiq-backend-svlz.onrender.com/health *(free tier wakes in ~30–50s on first request)*

---

## Screenshots
### Dispute Inbox
![Dispute Inbox](docs/screenshots/inbox.png)
### Case View
![Case View](docs/screenshots/case-view.png)
### Learning Timeline
![Learning Timeline](docs/screenshots/learning-timeline.png)

## Architecture

```mermaid
flowchart TD
    UI["React + Vite + TypeScript UI (5 Screens)"] --> API["FastAPI Backend"]
    API --> EC["1. Evidence Collector (Plain Python)"]
    API --> MS["2. Memory Service (Hindsight Only)"]
    API --> SS["3. Statistics Service (PostgreSQL Counts)"]
    EC --> DA["4. Decision Agent (Groq openai/gpt-oss-120b)"]
    MS -->|"arecall + areflect"| HC["Hindsight Cloud"]
    MS -->|"Memory OFF / Outage Notice"| DA
    SS -->|"All-time & 14d Window Stats"| DA
    DA -->|"5. Validated JSON + Reject Unknown IDs"| RD["Response Drafter"]
    RD --> HA["6. Human Edit & Approve"]
    HA --> BS["7. Simulated Bank Engine (Hidden Rules)"]
    BS --> PG["PostgreSQL (Neon / Docker)"]
    BS -->|"Idempotent aretain + op poll"| MS
    PG --> CD["Change Detector & Learning Timeline"]
```

### Module Boundaries

- [evidence_collector.py](backend/app/services/evidence_collector.py) — deterministic evidence extraction and untrusted customer-chat sanitization.
- [memory_service.py](backend/app/services/memory_service.py) — **the only module that communicates with Hindsight** (`aretain`, `arecall`, `areflect`, `operations.get_operation_status`).
- [statistics_service.py](backend/app/services/statistics_service.py) — computes all-time and 14-day window counts + evidence-pattern win rates directly from PostgreSQL rows.
- [decision_agent.py](backend/app/services/decision_agent.py) — calls Groq (`openai/gpt-oss-120b`), validates strict JSON, rejects hallucinated evidence keys or unverified `cited_case_ids`, handles rate-limit/schema errors, and falls back safely to `needs_manual_review`.
- [response_drafter.py](backend/app/services/response_drafter.py) — generates an editable response grounded solely in verified evidence.
- [outcome_service.py](backend/app/services/outcome_service.py) & [change_detector.py](backend/app/services/change_detector.py) — records human approval, simulates the bank outcome, retains lessons idempotently, and detects bank rule shifts.
- [bank_simulator.py](backend/app/services/bank_simulator.py) — isolated simulated bank engine holding hidden acceptance rules + noise; never imported by prompts, Hindsight, or the decision agent.

---

## How Hindsight Memory Is Used

DisputeIQ makes persistent, time-aware memory central to chargeback decisions:

1. **Retain (`aretain`)**: Every resolved dispute retains a structured, timestamped memory (`timestamp` = dispute date, `document_id` = `<scope>:<case_id>` for idempotency) containing the bank, verified card-network reason category, INR amount band, evidence sent, evidence missing, outcome (`won`/`lost`/`accepted`), bank comment, and seller note.
2. **Async Readiness**: After `aretain`, `memory_service.py` checks `operation_id`/`operation_ids` and polls `client.operations.get_operation_status` until terminal completion so recall never queries unindexed memories.
3. **Recall & Reflect (`arecall` + `areflect`)**:
   - `arecall` retrieves similar past cases for the current bank, category, and available evidence.
   - `areflect` synthesizes cross-case bank trends (e.g., noticing that `DeccanTrust Bank` shifted on Nov 15 from accepting `courier_tracking + delivery_otp` to requiring `signed_pod_photo` or `customer_chat_confirmation`).
4. **Strict Isolation**: Separate banks (`build_bank_id`) and strict tag filters (`tags_match="all_strict"`) isolate sellers, live demo sessions, and evaluation runs.
5. **Fair Memory OFF vs ON & Degraded Mode**: Memory OFF disables recall, reflection, and historical DB counts while keeping the exact same model, prompt template, and current evidence. If Hindsight is unreachable, `memory_service` returns an explicit degraded status shown in the UI—never failing silently.

---

## Quick Start (One Command with Docker Compose)

1. Copy `.env.example` to `.env` and fill in your `HINDSIGHT_API_KEY` and `GROQ_API_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL, FastAPI backend, and React frontend:
   ```bash
   docker-compose up --build
   ```
3. Open `http://localhost:5173`, enter `disputeiq-demo` (or your `DEMO_ACCESS_CODE`) in **Access Code**, and click **Reset Demo** once to sync the 24 seed history cases into Hindsight Cloud.

---

## Verification & Reproducible Evaluation

### Lint, Unit Tests, and Frontend Build
```bash
# Backend lint + 26 unit/integration/failure tests (mocked external services)
backend/.venv/Scripts/ruff.exe check backend/app backend/tests scripts
cd backend && ../.venv/Scripts/python.exe -m pytest -v

# Frontend typecheck & production build
cd frontend && npm run typecheck && npm run build
```

### Live Hindsight Proof & Unseen Evaluation
```bash
# 1. Verify live Hindsight retain -> poll -> recall -> tag isolation -> reflect
backend/.venv/Scripts/python.exe scripts/verify_hindsight.py

# 2. Reproduce unseen evaluation (30 unseen cases, seed=42; test cases never retained into tested bank)
backend/.venv/Scripts/python.exe scripts/run_evaluation.py --limit 30 --pace-seconds 16
```

### Measured Unseen Evaluation Results (`seed=42`, `n=30`, `openai/gpt-oss-120b`)

Results saved in [backend/data/evaluation_results.json](backend/data/evaluation_results.json):

| Method | Fight/Accept Accuracy | Evidence Exact Match | Evidence Recall | Net Simulated INR (vs ₹115,597 Oracle) | Cases to Adapt |
|---|---:|---:|---:|---:|---:|
| LLM without Memory | 46.7% | 16.7% | 53.3% | ₹64,637 | N/A |
| Simple Win-Rate Rule | 53.3% | 3.3% | 53.3% | ₹110,697 | 2 cases |
| **LLM with Hindsight** | **63.3%** | **60.0%** | **80.0%** | ₹67,588 | **1 case** |

*Note on honest comparison:* In the live 30-case run at `6.5s` pacing, **Simple Win-Rate Rule** achieved higher net simulated INR (`₹110,697`) because it never triggers Groq's 8,000 TPM free-tier rate limit or token truncation (which caused several LLM calls to fall back safely to `needs_manual_review` at ₹0 INR) and because submitting all available category evidence still wins on non-shifted banks despite low exact-match precision (`3.3%`). **LLM with Hindsight** achieved the highest action accuracy (`63.3%`), highest exact evidence selection (`60.0%`), highest evidence recall (`80.0%`), and adapted in **1 post-shift case**.

---

## Documentation & Deliverables

- [Band AI Collaboration Log](docs/band.md)
- [Free-Tier Deployment Guide (Neon + Render + Vercel)](docs/deployment.md)
- [Under-3-Minute Demo Script](docs/demo-script.md)

## Future Work

- Add retry/backoff or model fallback to avoid Groq 8,000 TPM free-tier rate-limit fallbacks during batch evaluation.
- Expand simulated issuing-bank scenarios and evaluation sets beyond `n=30`.
- Persist user-uploaded dispute evidence attachments.
