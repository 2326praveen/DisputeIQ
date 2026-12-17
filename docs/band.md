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

## Activity Log & Band Desktop Evidence

### Build Log (Module Split & Milestones)

| Phase | Date | Focus | Summary of Work |
|---|---|---|---|
| Phase 1 | 2026-12-16 | Repo & Hindsight Proof | Initialized DisputeIQ repo, Docker Compose, GitHub Actions CI, `.env.example`, `docs/band.md`, and `scripts/verify_hindsight.py`. |
| Phase 2 | 2026-12-16 | Data & Simulator | PostgreSQL schema (`Dispute`, `DecisionRun`, `RuleShiftAlert`), reproducible 24/6/36 generator, and hidden-rule bank simulator. |
| Phase 3 | 2026-12-16 | Memory & Decision | Evidence collector, Hindsight `memory_service`, DB `statistics_service`, Groq `decision_agent`, and `response_drafter`. |
| Phase 4 | 2026-12-16 | Outcome Loop | Idempotent outcome loop, `change_detector`, `X-Access-Code` + rate limiter, `/api/demo/reset`, and `/api/timeline`. |
| Phase 5 | 2026-12-16 | React Frontend | Five React screens (Inbox, Case, Compare, Learning Timeline, Evaluation) + demo reset + projector layout. |
| Phase 6 | 2026-12-16 | Evaluation & Tests | Unseen evaluation script (`scripts/run_evaluation.py`), 30-case live run, and failure-mode tests. |
| Phase 7 | 2026-12-16 | Deployment & Launch | Vercel + Render + Neon configs, Neon SSL URL normalization, `README.md` Mermaid diagram, and demo script. |

### Verified Band AI Desktop Session (2026-12-17)

- **Room:** `DisputeIQ — Codex Review` (`ee3655c5-2128-4c06-9f67-59945b276cf6`)
- **Review Agent:** `DisputeIQ Codex` (`@duggempudipraveenkumarre/disputeiq-codex`, ID `ccb9313a-e5e0-450e-bbef-70a1c3e60f03`, Codex CLI runtime)
- **Reviewed Files:** `backend/app/services/memory_service.py`, `backend/app/services/decision_agent.py`, `backend/app/services/change_detector.py`, `frontend/src/components/TimelineScreen.tsx`
- **Review Highlights:** Verified double-enforced Hindsight isolation (`scope_id` banks + `seller:<id>` / `scope:<id>` tags with `tags_match="all_strict"`), Groq `BadRequestError` tool-call fallback to `json_object` mode with strict evidence/case-ID validation, and cumulative `1/5/20` milestone calculations (noting that `1/5/20` reflects dataset chronology across `seed_history` + `demo_inbox`).

#### 1. Creating the Local Reviewer Agent (`DisputeIQ Codex`)
![Creating DisputeIQ Codex in Band Desktop](screenshots/band-codex-agent.png)

#### 2. Band Room Setup (`DisputeIQ — Codex Review`)
![Band Room Setup with DisputeIQ Codex](screenshots/band-room-setup.png)

#### 3. Live Codex Code Review Inside Band Desktop
![DisputeIQ Codex Live Code Review](screenshots/band-codex-review.jpg)
