# Deploying DisputeIQ (Free Tier: Neon + Render + Vercel)

> **Reminder:** Never commit `.env` or real API keys. Set all secrets in the Render and Vercel dashboards.

---

## 1. PostgreSQL on Neon (Free Tier)

1. Sign up at https://neon.tech and create a new project named `disputeiq`.
2. Copy the **Connection String** (e.g. `postgresql://user:pass@ep-xxx.aws.neon.tech/neondb?sslmode=require`).
3. Keep this URL for `DATABASE_URL` on Render (`backend/app/db/session.py` automatically normalizes `postgresql://` and `?sslmode=require` for `asyncpg`).

---

## 2. Backend API on Render (Free Web Service)

1. Push this repository to GitHub (make sure `.env` is NOT committed).
2. Open https://dashboard.render.com → **New +** → **Blueprint** (or **Web Service**), connect your GitHub repo, and use [render.yaml](../render.yaml).
3. Set the required secret environment variables in Render:
   - `DATABASE_URL`: your Neon connection string
   - `HINDSIGHT_API_KEY`: your Hindsight Cloud key (`hsk_...`)
   - `GROQ_API_KEY`: your Groq key (`gsk_...`)
   - `DEMO_ACCESS_CODE`: choose a strong demo access code to protect your free credits
   - `CORS_ORIGINS`: initially `http://localhost:5173`, then update to `https://<your-vercel-domain>.vercel.app` after Step 3.
4. Wait for deploy and verify `https://<your-render-service>.onrender.com/health` returns `"status": "ok"`.
   *(Note: Render Free services spin down after 15 minutes of inactivity; the first wake-up request takes ~30–50 seconds.)*

---

## 3. Frontend on Vercel (Hobby Free Tier)

1. Open https://vercel.com/new and import your GitHub repository.
2. Set **Root Directory** to `frontend`.
3. Framework Preset: **Vite** (`npm run build`, output directory `dist`).
4. Add Environment Variable:
   - `VITE_API_URL` = `https://<your-render-service>.onrender.com`
5. Deploy, copy your `https://<your-project>.vercel.app` URL, and add it to `CORS_ORIGINS` on Render.

---

## 4. Initialize the Live Demo Memory

1. Open your deployed Vercel URL.
2. Enter your `DEMO_ACCESS_CODE` in the top **Access Code** input.
3. Click **Reset Demo** once to ensure the 24 seed history disputes are synced into your Hindsight Cloud `"demo"` bank.
