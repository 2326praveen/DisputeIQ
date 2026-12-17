# DisputeIQ — Under-3-Minute Demo Script

**Total Target Time:** 2 minutes 45 seconds  
**Persona & Scenario:** **Ananya Rao** (Operations Lead at simulated D2C merchant **CraftCart India**) reviewing a ₹8,490 `Not Received` chargeback (`DSP-LIVE-001`) filed by customer **Meera Iyer** via **DeccanTrust Bank**.

**Pre-Demo Prep:**
- Open DisputeIQ on Vercel (`https://frontend-ten-alpha-33.vercel.app`) or `http://localhost:5173` on a 1280×720+ projector layout.
- Enter your `DEMO_ACCESS_CODE` in the top **Access Code** input and click **Reset Demo** once so PostgreSQL and Hindsight Cloud have the 24 seed cases synced.

---

### 0:00 – 0:25 | Persona, Problem & Simulation Disclaimer (Screen 1: Inbox)
- **Show:** The **1. Inbox** tab and point to the yellow simulation banner and **Ananya Rao (CraftCart India)** header.
- **Say:**
  > "Meet Ananya Rao, Ops Lead at CraftCart India. Every week she faces INR chargebacks—and if she fights a case with outdated evidence, she loses the ₹8,490 order plus a ₹350 representment fee. All orders, customers, issuing banks, and outcomes here are simulated; nothing is sent to a real bank."
- **Point out:** Disputes are sorted by deadline and INR at risk, including **Meera Iyer's** ₹8,490 `Not Received` dispute (`DSP-LIVE-001`) and **Kabir Malhotra's** ₹4,290 dispute (`DSP-LIVE-002`), both at `DeccanTrust Bank`.

---

### 0:25 – 1:15 | Memory OFF vs Memory ON Side-by-Side (Screen 3: Compare)
- **Action:** Click **Compare** on **`DSP-LIVE-001`** (`Meera Iyer`, ₹8,490) and click **Run Side-by-Side**.
- **Show Left Column (Memory OFF):**
  > "Both columns run Groq's `openai/gpt-oss-120b` with the exact same prompt and evidence. With **Memory OFF**, Ananya gets generic advice—dumping extra evidence keys with zero cited cases and no awareness that DeccanTrust changed its rules."
- **Show Right Column (Memory ON):**
  > "With **Hindsight Memory ON**, DisputeIQ recalls resolved DeccanTrust cases, runs `reflect`, and pairs that with exact PostgreSQL win-rate windows. It cites `DSP-SEED-018` and `DSP-SEED-022`, warns that DeccanTrust stopped accepting Delivery OTP alone on November 15, and selects `signed_pod_photo` to win Meera Iyer's case—while on Kabir Malhotra's `DSP-LIVE-002` (which lacks a signed POD), it recommends accepting liability to save the ₹350 fee."

---

### 1:15 – 1:55 | Learning Progression (1 → 5 → 20) & Rule Shift (Screen 4: Learning Timeline)
- **Action:** Switch to **4. Learning Timeline**.
- **Show:** The **Learning Progression (Interactions 1 → 5 → 20)** cards, the red **Detected Rule / Advice Shifts** card for `DeccanTrust Bank — Not Received`, and the bank outcome table.
- **Say:**
  > "You can see the agent get smarter over time: at Interaction 1 it only knows a single DeccanTrust win; by Interaction 5 it has mapped precedents across all 3 banks and 4 categories; and by Interaction 20 it catches DeccanTrust's November 15 policy shift where OTP-only cases (`DSP-SEED-018`, `DSP-SEED-019`) dropped to 0% wins until `signed_pod_photo` (`DSP-SEED-022`) restored wins."

---

### 1:55 – 2:20 | Human Approval & Outcome Retention (Screen 2: Case View)
- **Action:** Switch to **2. Case View** for `DSP-LIVE-001`, show the verified evidence, untrusted customer chat isolation, edit/add a short seller note from Ananya, and click **Approve & Submit Fight**.
- **Say:**
  > "Ananya always reviews and edits the draft first. When she approves, our simulated bank resolves the case, updates Neon Postgres, and idempotently retains the lesson in Hindsight—so future disputes learn immediately."

---

### 2:20 – 2:45 | Measured Evaluation on Unseen Cases (Screen 5: Evaluation)
- **Action:** Switch to **5. Evaluation**.
- **Show:** The measured comparison table from `scripts/run_evaluation.py` (30 unseen cases, test cases never retained into tested memory).
- **Say:**
  > "On 30 unseen simulated cases without leaking test data into memory, `LLM with Hindsight` reached 63.3% action accuracy, jumped from 16.7% to 60.0% on exact evidence selection, and adapted in 1 post-shift case—while we honestly report where the simple win-rate rule led on net INR when free-tier TPM limits caused LLM manual-review fallbacks. Again, all data is simulated. Thank you!"
