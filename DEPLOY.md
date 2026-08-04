# Deploying the dashboard

The dashboard (`webapp/`) is a normal FastAPI app — it runs locally, but
"anyone can go to it" requires actually hosting it somewhere with a public
URL. This repo doesn't have hosting infrastructure baked in (nothing here
runs unless you deploy it), so here's the fastest path to a real URL.

## Before you deploy: protect your API costs

By default the dashboard computes its AI summary with `run_agent_demo` —
free, deterministic, no API key needed. That's the safe default for a
public page. **Do not** set `ANTHROPIC_API_KEY` on a public deployment
unless you also set `DASHBOARD_ADMIN_TOKEN` — without it, the
`/api/refresh?live=true` endpoint is open, and anyone who finds it can
trigger real, billed API calls on your key repeatedly.

```
DASHBOARD_ADMIN_TOKEN=<pick something random>
```

With that set, `/api/refresh?live=true` requires an `X-Admin-Token` header
matching it. The plain `/api/refresh`, `/api/events`, and
`/api/events/simulate` endpoints (all free, demo mode) stay open either
way — those are what the page's own buttons call.

The **chat assistant** (`/api/chat`) is different: it's meant for real
visitors to use once you've opted into `ANTHROPIC_API_KEY`, so it's not
behind the admin token — instead it has its own per-IP rate limit (8
questions/10min by default, tune with `CHAT_RATE_LIMIT_PER_10MIN`). That
limits worst-case cost per visitor but doesn't eliminate it; keep an eye on
your Anthropic usage dashboard for the first while after enabling it
publicly, same as you would for any metered API on a public page.

## Before you deploy: pick a database

The dashboard reads from a database, not a CSV. By default that's a local
SQLite file (`data/experiment.db`) — zero setup, but **it lives on the
host's disk**, and Render/Railway/Fly's free web service disks are
ephemeral: a redeploy or restart can wipe it. Fine for a demo, not fine if
you actually want the data to survive.

If you want it to persist:
1. Create a free database at [neon.com](https://neon.com) (permanent free
   tier, no card, Postgres) — or Supabase/Railway Postgres, same idea.
2. Copy the connection string it gives you.
3. Set it as an environment variable on your host:
   ```
   DATABASE_URL=postgresql://user:pass@host/dbname
   ```
No code changes needed — `src/db.py` is plain SQLAlchemy, same schema
either way.

## Option 1: Render (simplest, has a free tier)

1. Push this folder to a GitHub repo.
2. [render.com](https://render.com) → New → Web Service → connect the repo.
3. Render auto-detects the `Dockerfile`. If it asks: build command is
   handled by Docker, no start command needed.
4. Add environment variables (Render dashboard → Environment):
   - `EXPERIMENT_NAME` (optional, defaults to `checkout-redesign-v2`)
   - `DASHBOARD_ADMIN_TOKEN` (recommended, see above)
   - `DATABASE_URL` (recommended — a free Neon Postgres URL, so data
     survives restarts instead of living on Render's ephemeral disk)
   - **Chat, pick one:**
     - `CHAT_PROVIDER=groq` + `GROQ_API_KEY` — free, fast, and actually
       works on a deployed server (recommended default for a public link)
     - `CHAT_PROVIDER=anthropic` + `ANTHROPIC_API_KEY` — costs money per
       question, higher quality tool-calling
     - Leave `CHAT_PROVIDER` unset entirely — chat panel stays visible but
       inert, dashboard itself still fully works, $0 no matter what
     - **Don't** set `CHAT_PROVIDER=ollama` here — Ollama runs on your
       laptop, not on Render, so every visitor would just see "can't
       reach Ollama"
5. Deploy. Render gives you a `https://<your-app>.onrender.com` URL —
   that's the link you actually share.

Free tier note: the instance sleeps after inactivity and takes ~30s to
wake on the next visit. Fine for a portfolio link, not for a real product.

## Option 2: Railway

1. [railway.app](https://railway.app) → New Project → Deploy from GitHub repo.
2. Railway also auto-detects the `Dockerfile`.
3. Same environment variables as above, set under Variables.
4. Railway assigns a `*.up.railway.app` URL (or attach your own domain).

## Option 3: Fly.io

```bash
fly launch          # detects the Dockerfile, asks a few questions
fly secrets set DASHBOARD_ADMIN_TOKEN=... ANTHROPIC_API_KEY=...
fly deploy
```

## Running it yourself in the meantime

```bash
pip install -r requirements.txt
uvicorn webapp.main:app --reload --port 8000
# open http://127.0.0.1:8000
```

Point it at a real experiment export instead of synthetic data with:
```bash
EXPERIMENT_CSV=path/to/experiment.csv uvicorn webapp.main:app --port 8000
```
