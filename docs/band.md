# Band AI Desktop Collaboration Log

DisputeIQ is built by a solo developer orchestrating specialized local coding agents inside **Band AI Desktop** (`https://www.band.ai`).

## Proposed Multi-Agent Split in Band AI

Even as a solo builder, splitting the codebase by module boundary inside a shared Band room keeps context clean, avoids merge conflicts, and creates clear review handoffs:

| Band Agent Role | Owned Modules & Responsibilities | Handoff Outputs |
|---|---|---|
| **Agent A — Core Data & Memory** | PostgreSQL schema, `bank_simulator`, `seed_generator`, `memory_service` (the **only** module talking to Hindsight Cloud) | Deterministic seed/unseen datasets, typed DB repositories, tag-isolated `retain`/`recall`/`reflect` wrapper |
| **Agent B — Decision & Evaluation** | `evidence_collector`, `statistics_service`, `decision_agent` (Groq `openai/gpt-oss-120b` + JSON validation + retries), `response_drafter`, evaluation runner | Validated decision schema, hallucination guard (reject unknown case IDs/evidence), benchmark metrics script |
| **Agent C — Frontend & Delivery** | React/Vite/TypeScript 5 screens (Inbox, Case, Compare, Learning Timeline, Evaluation), demo reset, access code gate, `README.md` & deployment configs | Projector-friendly UI with loading/empty/error states, live Vercel + Render + Neon deployment |

### Band Room Workflow Rules
1. **Plan First:** Share the phase plan in the Band room before editing code.
2. **Boundary Isolation:** Only Agent A modifies `memory_service`; only Agent B modifies `decision_agent` and `statistics_service`; only Agent C modifies `frontend/src/`.
3. **Review Handoff:** Before moving to the next phase, run `pytest` and `npm run build`, post the verification output in the Band room, and review the diff.

---

## Activity Log & Screenshot Placeholders

| Phase | Date | Agent(s) | Summary of Work | Screenshot |
|---|---|---|---|---|
| Phase 1 | 2026-12-16 | Coordinator + Band Room | Initialized DisputeIQ repo, Docker Compose, GitHub Actions CI, `.env.example`, `docs/band.md`, and `scripts/verify_hindsight.py`. | `![Band Room Setup](screenshots/band-phase1-setup.png)` *(placeholder — add after installing Band Desktop)* |
| Phase 2 | 2026-12-16 | Agent A | PostgreSQL schema (`Dispute`, `DecisionRun`, `RuleShiftAlert`), reproducible 24/6/36 generator, and hidden-rule bank simulator. | `![Band Phase 2 Handoff](screenshots/band-phase2-simulator.png)` *(placeholder)* |
| Phase 3 | 2026-12-16 | Agent A + B | Evidence collector, Hindsight `memory_service`, DB `statistics_service`, Groq `decision_agent`, and `response_drafter`. | `![Band Phase 3 Review](screenshots/band-phase3-decision.png)` *(placeholder)* |
| Phase 4 | 2026-12-16 | Agent B | Idempotent outcome loop, `change_detector`, `X-Access-Code` + rate limiter, `/api/demo/reset`, and `/api/timeline`. | `![Band Phase 4 Learning](screenshots/band-phase4-outcome.png)` *(placeholder)* |
| Phase 5 | 2026-12-16 | Agent C | Five React screens (Inbox, Case, Compare, Learning Timeline, Evaluation) + demo reset + projector layout. | `![Band Phase 5 UI](screenshots/band-phase5-ui.png)` *(placeholder)* |
| Phase 6 | 2026-12-16 | Agent B | Unseen evaluation script (`scripts/run_evaluation.py`), 30-case live run, and failure-mode tests. | `![Band Phase 6 Eval](screenshots/band-phase6-eval.png)` *(placeholder)* |
| Phase 7 | 2026-12-16 | Coordinator | Vercel + Render + Neon configs, Neon SSL URL normalization, `README.md` Mermaid diagram, demo script & content drafts. | `![Band Phase 7 Launch](screenshots/band-phase7-deploy.png)` *(placeholder)* |
