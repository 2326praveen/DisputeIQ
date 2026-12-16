# DisputeIQ — Content Deliverables (Solo Builder Drafts)

Prepared for the hackathon content submission requirements (Article, Social Post, and Short Video Script).

---

## 1. Technical Article Draft (Dev.to / Hashnode / Medium)

**Title:** *Why Stateless AI Agents Lose Chargebacks — Building DisputeIQ with Hindsight Memory*

Chargeback teams have a frustrating problem: an evidence bundle that won 95% of disputes at an issuing bank last month can suddenly start losing this week because the bank updated its representment policy.

A stateless LLM doesn't know that. Give it tracking + delivery OTP today, and it will confidently tell a merchant to fight—burning representment fees on a losing strategy.

For HackWithHyderabad 4.0, I built **DisputeIQ** (with simulated Indian e-commerce orders in INR and 3 fictional issuing banks) to test whether persistent, time-aware memory via **Hindsight** + fast structured inference on **Groq** (`openai/gpt-oss-120b`) solves this cleanly.

### Separation of Concerns
1. **Plain Code First:** `evidence_collector.py` extracts verified order/shipping artifacts and treats customer chat strictly as untrusted data. `statistics_service.py` computes all-time vs 14-day win-rate windows in PostgreSQL—never asking the LLM to do math.
2. **Hindsight Memory (`memory_service.py`):** The single module talking to Hindsight Cloud:
   - `aretain` stores each resolved case with its `timestamp`, `document_id`, bank, reason category, INR band, evidence sent/missing, bank comment, and seller note, polling async operations until indexed.
   - `arecall` + `areflect` retrieve similar past cases and synthesize bank-level shifts using strict tag isolation (`tags_match="all_strict"`).
3. **Strict Guardrails (`decision_agent.py`):** Outputs are validated against a Pydantic schema; any non-existent evidence key or unverified case ID is rejected and retried, falling back safely to `needs_manual_review` on rate limits or malformed JSON.

### Honest Evaluation Results (`n=30` Unseen Simulated Cases, `seed=42`)
Testing without leaking unseen cases into memory:
- **LLM without Memory:** `46.7%` fight/accept accuracy, `16.7%` exact evidence match, `₹64,637` net INR.
- **Simple Win-Rate Rule:** `53.3%` accuracy, `3.3%` exact evidence match, `₹110,697` net INR, adapted in `2` cases.
- **LLM with Hindsight:** `63.3%` accuracy, `60.0%` exact evidence match (`80.0%` recall), `₹67,588` net INR, adapted in **`1` case**.

Sharing the honest nuance: on Groq's 8,000 TPM free tier, a few LLM calls hit rate limits and safely deferred to `needs_manual_review` (scoring ₹0 INR), letting the deterministic rule take the lead on raw INR—while Hindsight clearly dominated evidence precision (`60.0%` vs `3.3%`) and adaptation speed (`1` case).

---

## 2. Social Media Post Draft (LinkedIn / X)

Stateless AI agents fail when the real world shifts under them.

For HackWithHyderabad 4.0, I built **DisputeIQ** — an AI chargeback decision agent that remembers past outcomes with **@VectorizeIO Hindsight** and runs on **@GroqInc (`openai/gpt-oss-120b`)**.

The core test:
- Before Nov 15, `courier_tracking + delivery_otp` wins 100% of "Not Received" disputes at a simulated issuing bank.
- Mid-timeline, the bank's hidden rule changes to require a `signed_pod_photo`.
- **Without memory:** the LLM keeps recommending generic evidence and cites zero precedents.
- **With Hindsight (`retain` + `recall` + `reflect`):** it spots the bank comment trend, cites the exact losing & winning cases, switches evidence (or advises accepting to save the ₹350 fee), and adapts in 1 post-shift case.

On 30 unseen simulated cases:
- Exact evidence match jumped from **16.7% → 60.0%**
- Fight/accept accuracy jumped from **46.7% → 63.3%**
- Built cleanly with FastAPI, PostgreSQL, React/TypeScript, Band AI Desktop, Docker Compose, and GitHub Actions.

*(All orders, banks, and outcomes are simulated.)*

#AIAgents #Hindsight #Groq #HackWithHyderabad #BuildInPublic

---

## 3. Short Video Script Draft (60–75 Seconds)

- **[0:00–0:15] Hook (Inbox Screen):**  
  "What happens when an issuing bank quietly changes its chargeback rules? A stateless LLM keeps using last month's playbook—and keeps losing. I built DisputeIQ with Hindsight memory to fix that."
- **[0:15–0:35] Side-by-Side Proof (Compare Screen):**  
  "Here's the exact same simulated dispute in INR on Groq's `openai/gpt-oss-120b`. On the left, Memory OFF gives generic advice with zero case citations. On the right, Hindsight recalls recent DeccanTrust losses, reflects on the Nov 15 policy shift, and pins down the exact `signed_pod_photo` needed to win."
- **[0:35–0:55] Learning Loop (Timeline & Case View):**  
  "In the Learning Timeline, you can see the exact inflection point where old evidence dropped from 100% to 0% wins—and where adding the new proof restored wins. Every human-approved outcome is retained idempotently back into Hindsight."
- **[0:55–1:10] Measured Results & Close (Evaluation Screen):**  
  "Across 30 unseen simulated disputes, Hindsight raised exact evidence match from 16.7% to 60% and adapted in a single post-shift case. Full code, Docker Compose setup, and evaluation script are on GitHub!"
