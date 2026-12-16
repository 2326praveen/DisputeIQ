# DisputeIQ — Under-3-Minute Demo Script

**Total Target Time:** 2 minutes 45 seconds  
**Pre-Demo Prep:**
- Open DisputeIQ in Chrome at `http://localhost:5173` (or your Vercel URL) on a 1280×720+ projector layout.
- Enter your `DEMO_ACCESS_CODE` (`disputeiq-demo`) in the header and click **Reset Demo** so the 24 seed history disputes are cleanly loaded into PostgreSQL and Hindsight Cloud.

---

### 0:00 – 0:25 | Setup & Simulation Disclaimer (Screen 1: Inbox)
- **Show:** The **1. Inbox** tab and point to the yellow top banner.
- **Say:**
  > "DisputeIQ helps Indian online sellers decide whether to fight or accept chargebacks—and learns when an issuing bank silently changes its rules. Everything here—orders, INR amounts, customers, and the three issuing banks—is simulated; nothing is sent to a real bank."
- **Point out:** Disputes are sorted by deadline and INR amount at risk (`DSP-LIVE-001` at `DeccanTrust Bank` for ₹8,490, `DSP-LIVE-002` at `DeccanTrust Bank` for ₹4,290).

---

### 0:25 – 1:15 | Memory OFF vs Memory ON Side-by-Side (Screen 3: Compare)
- **Action:** Click **Compare** on **`DSP-LIVE-001`** (or **`DSP-LIVE-002`**) and click **Run Side-by-Side**.
- **Show Left Column (Memory OFF):**
  > "Both columns use the exact same `openai/gpt-oss-120b` model, same prompt, and identical evidence. With **Memory OFF**, the agent gives generic advice—for example, dumping a long list of evidence keys or assuming delivery OTP is always enough, with zero cited cases."
- **Show Right Column (Memory ON):**
  > "With **Hindsight Memory ON**, it recalls resolved `DeccanTrust Bank` cases, runs `reflect`, and combines that with exact PostgreSQL win-rate windows. It cites specific past cases like `DSP-SEED-018` and `DSP-SEED-022`, explains that DeccanTrust stopped accepting OTP alone on November 15, and specifically selects `signed_pod_photo` (on `DSP-LIVE-001`)—or recommends `accept` (on `DSP-LIVE-002`, where signed POD is missing) so the seller doesn't burn the ₹350 representment fee."

---

### 1:15 – 1:55 | Bank Rule Change & Learning Timeline (Screen 4: Learning Timeline)
- **Action:** Switch to **4. Learning Timeline**.
- **Show:** The red **Detected Rule / Advice Shifts** card for `DeccanTrust Bank — Not Received` plus the chronological table below it.
- **Say:**
  > "Here is why the advice changed. Before November 15, `courier_tracking` + `delivery_otp` won 100% at DeccanTrust. Then the bank's hidden rule changed. Cases `DSP-SEED-018` and `DSP-SEED-019` lost with a policy-update comment, dropping recent old-pattern wins to 0%. Once `signed_pod_photo` or `customer_chat_confirmation` was added in `DSP-SEED-022` and `DSP-SEED-024`, wins returned."

---

### 1:55 – 2:20 | Human Approval & Outcome Retention (Screen 2: Case View)
- **Action:** Switch to **2. Case View** for `DSP-LIVE-001`, show the editable draft and untrusted customer chat box, edit/add a short seller note, and click **Approve & Submit Fight**.
- **Say:**
  > "A human always reviews and edits the draft before submission. On approval, our simulated bank resolves the case, updates PostgreSQL, and idempotently retains the lesson in Hindsight—storing the event date, evidence sent/missing, outcome, and bank comment."

---

### 2:20 – 2:45 | Measured Evaluation on Unseen Cases (Screen 5: Evaluation)
- **Action:** Switch to **5. Evaluation**.
- **Show:** The measured comparison table from `scripts/run_evaluation.py` (30 unseen cases, test cases never retained into tested memory).
- **Say:**
  > "Finally, we benchmarked 30 unseen simulated disputes across three methods without leaking test cases into memory. `LLM with Hindsight` achieved the highest action accuracy at 63.3%, jumped from 16.7% to 60.0% on exact evidence selection, and adapted in 1 post-shift case—while we also honestly report where a simple win-rate rule did better on raw net INR when free-tier rate limits caused the LLM to defer to manual review. Again, all data and outcomes are simulated. Thank you!"
