# Verdict
See : [https://dashboard.render.com/web/srv-d9p6q9fqj5pc73dj8r1g/deploys/dep-d9p6q9vqj5pc73dj8rjg?r=2026-08-04%4022%3A51%3A23%7E2026-08-04%4022%3A54%3A39](https://verdict-llm-verified-a-b-test-analysis.onrender.com/)

An LLM agent that turns a raw A/B test dataset into a PM-ready executive
summary — and then checks its own summary against the numbers that actually
came out of the statistics, so it can't quietly make something up.

Built to close a specific gap: a product-analytics pipeline (significance
testing, sample ratio mismatch checks, minimum detectable effect, cohort
segmentation) wired to an LLM through real tool-calling, with a guardrail
layer, a live database-backed dashboard, and an MCP server on top — not
just a prompt-and-hope wrapper.

## Why this exists

Most "LLM + analytics" demos either (a) let the model free-associate over a
CSV and hope the numbers it says are right, or (b) do the stats separately
and paste an LLM-written paragraph on top with no link between the two. This
project forces the connection: **the LLM is only allowed to state numbers it
got from a tool call**, and a guardrail step verifies that after the fact.

## Architecture

```mermaid
flowchart LR
    A[Experiment CSV<br/>or synthetic generator] --> B[Toolbox<br/>stats_engine.py]
    B <--> C[Claude agent loop<br/>tool-calling]
    C --> D[Narrative summary]
    B -.ground truth ledger.-> E[Guardrail check<br/>guardrails.py]
    D --> E
    E --> F[Markdown report]
    B --> G[MCP server<br/>same tools, any MCP client]
```

1. **`stats_engine.py`** — pure, unit-tested stats: two-proportion z-test,
   Welch's t-test, sample ratio mismatch (chi-square), minimum detectable
   effect, cohort breakdown. No LLM code in here at all.
2. **`tools.py`** — wraps those functions as Anthropic tool-use schemas, and
   logs every call + result to a `ledger` (the ground truth).
3. **`agent.py`** — the agentic loop. System prompt forbids Claude from
   stating a number it didn't get from a tool. Runs live against the API,
   or via `--demo` with a scripted tool sequence (no API key needed).
4. **`guardrails.py`** — after the narrative is generated, extracts every
   number in it and checks it's traceable to the ledger within tolerance,
   plus a couple of domain policy checks (e.g. don't say "ship" when SRM
   was detected).
5. **`mcp_server.py`** — the same five tools, exposed as an MCP server so
   they're usable from Claude Desktop, Claude Code, or any other MCP client
   — not just this repo's own CLI.

## Quickstart

```bash
pip install -r requirements.txt

# No API key needed — runs a scripted tool sequence through the real
# stats engine and guardrail check:
python cli.py --demo

# Simulate a broken experiment (sample ratio mismatch) and watch the
# guardrail catch it:
python cli.py --demo --srm-bias 0.15

# With a real Anthropic API key (put it in .env, see .env.example):
python cli.py

# Bring your own experiment export:
python cli.py --data path/to/experiment.csv --demo

# Run the test suite:
pytest tests/ -v
```

## Testing the LLM agent

There are two different things worth testing here, and they need different
approaches:

**1. The agent's control flow (`run_agent`'s loop logic) — mocked, free, in CI.**
`tests/test_agent.py` fakes `anthropic.Anthropic` so `messages.create()`
returns a scripted sequence of responses (tool_use, tool_use, end_turn). This
pins down the stuff that's actually your code's responsibility and easy to
silently break: does it call tools when told to, log them to the ledger, stop
on `end_turn`, and not loop forever if the model never stops calling tools.
No API key, no cost, runs every time with `pytest tests/`.

```bash
pytest tests/test_agent.py -v
```

**2. Whether the real model's output is any good — a live smoke test, run
deliberately.** Mocks can't tell you if Claude actually follows the system
prompt's rules against a live model. For that:

```bash
python cli.py                # uses ANTHROPIC_API_KEY from .env
cat sample_output/report.md  # check the "Guardrail Check" section
```

The guardrail check *is* your live eval — if it says PASSED, every number in
that run's narrative traced back to a real tool result. Run it a handful of
times (data changes each run) and watch for:
- Guardrail failures (unverified numbers, or an SRM/"ship" contradiction)
- Whether it actually calls `check_sample_ratio_mismatch` first, as instructed
- Whether it calls `compute_minimum_detectable_effect` when a metric isn't
  significant, instead of just calling it "no effect"

If you want a repeatable live eval instead of eyeballing it, loop `cli.py`
over a few fixed seeds/`--srm-bias` values, save the `Guardrail Check` line
from each report, and track pass rate over time — cheap way to catch a
prompt or model change silently degrading the summaries.

## Sample output

```
Sample ratio check passed (observed split 0.5).
Conversion rate moved from 8.14% to 9.28% (+14.00% relative), a
statistically significant change (p=0.04324).
Revenue per user moved from $3.37 to $4.13 (+22.54% relative), a
statistically significant change (p=0.00409).
Cohort breakdown shows relative lift ranging from +4.7% to +21.7%
across 4 signup cohorts.

Recommendation: Ship — conversion lift is significant and positive.

## Guardrail Check
PASSED — all 12 numeric claims in the summary trace back to a tool result.
```

Full reports (including the broken-experiment / SRM case) are in
`sample_output/`.

## Dashboard

A live web dashboard (`webapp/`) — FastAPI backend, no-framework HTML/JS
frontend — backed by a real database instead of a static CSV. New rows
trigger an immediate recompute, and any open browser tab picks up the
change on its own (polls every 8s), so it behaves like a live instrument,
not a one-time report.

```bash
uvicorn webapp.main:app --reload --port 8000
# open http://127.0.0.1:8000
```

First run creates `data/experiment.db` (SQLite) and seeds it with 5,000
starter rows so the dashboard isn't blank. From there:
- The **"Simulate 50 new signups"** button inserts synthetic rows and
  recomputes immediately — watch the numbers move.
- `POST /api/events` inserts one real row (e.g. wire this to your app's
  actual signup/purchase event) and recomputes on the spot:
  ```bash
  curl -X POST localhost:8000/api/events \
    -H "Content-Type: application/json" \
    -d '{"group": "treatment", "converted": 1, "revenue": 55.50}'
  ```
- `POST /api/events/simulate?n=200` does the same in bulk, for load-testing
  or demoing the live-update behavior without a UI.

**Database:** defaults to local SQLite, zero setup. Point `DATABASE_URL` at
a real Postgres instance (e.g. [Neon](https://neon.com), which has a
permanent free tier) to persist data across restarts/redeploys instead of
losing it on an ephemeral host disk:
```bash
DATABASE_URL=postgresql://user:pass@host/dbname uvicorn webapp.main:app
```
Same code either way — it's plain SQLAlchemy Core (`src/db.py`), not
SQLite-specific.

It also shows a verification seal driven by the same guardrail check from
the CLI, and the live-LLM narrative path is deliberately gated behind an
admin token — see `DEPLOY.md` before exposing this publicly, especially if
you set `ANTHROPIC_API_KEY`.

### AI assistant (chat)

An "Ask the Assistant" panel lets a visitor ask free-form follow-up
questions about the current data — same five tools as the executive
summary, called on demand instead of in a fixed sequence, so it can answer
things the one-shot narrative never ran (a different cohort cut, a power
calculation at a hypothetical sample size, a decomposition of where a
revenue lift is coming from). Every answer is guardrail-checked the same
way the summary is.

This is the one feature in the project that costs real money per use once
`ANTHROPIC_API_KEY` is set on a public deployment — each question is a live
API call, unlike everything else here which defaults to free. Two
safeguards are built in:
- `GET /api/chat/status` reports whether it's actually configured, so the
  frontend disables the input instead of silently failing.
- A per-IP rate limit (`CHAT_RATE_LIMIT_PER_10MIN`, default 8 questions per
  10 minutes) — this endpoint is deliberately **not** behind the admin
  token like `/api/refresh?live=true` is, since real visitors are supposed
  to use it. The rate limit is the actual safeguard here, not a secret.

Without `ANTHROPIC_API_KEY` set, the panel stays visible but explains
itself and doesn't accept questions — nothing breaks, it just costs
nothing.

### Local, zero-cost chat (Ollama)

Don't want to spend anything at all, ever, and don't mind it running only on
your own machine? Run the assistant against a model on your own hardware —
same tools, same guardrail check, genuinely $0:

1. Install [Ollama](https://ollama.com) (Mac/Windows/Linux app or CLI).
2. Pull a tool-calling-capable model — `qwen3` is the default this project
   expects. If it's slow on your machine (local reasoning models can be —
   see "Choosing a chat provider" below), a smaller tag is faster:
   ```bash
   ollama pull qwen3        # or: ollama pull qwen3:4b
   ```
3. In `.env`, set `CHAT_PROVIDER=ollama` (and `OLLAMA_MODEL=qwen3:4b` if you
   used the smaller tag).
4. Make sure Ollama is running (open the app, or `ollama serve`), then start
   the dashboard as usual.

**Important:** this only works when you're running the dashboard yourself.
Ollama talks to `localhost:11434` — a deployed server has no way to reach
your laptop, so `CHAT_PROVIDER=ollama` on a public deployment will just show
"can't reach Ollama" to every visitor. Use `groq` (below) for a deployed
dashboard instead.

### Free, cloud-hosted chat (Groq) — recommended for a deployed dashboard

Groq gives you a real cloud API, free, no credit card, and fast — this is
the one that actually works once you deploy, unlike Ollama.

1. Sign up at [console.groq.com](https://console.groq.com) (no card needed).
2. Create an API key.
3. In `.env`:
   ```
   CHAT_PROVIDER=groq
   GROQ_API_KEY=gsk_...
   ```
4. Restart the dashboard — badge should read **groq · free**.

Free tier is generous enough for a low-traffic dashboard (30 requests/min,
thousands/day) but is still a shared rate limit — if you deploy this
publicly and it gets real traffic, you could hit it. The `/api/chat` rate
limiter in this project protects you either way.

### Choosing a chat provider

| | Cost | Speed | Works when deployed? | Tool-calling reliability |
|---|---|---|---|---|
| `anthropic` | Paid per question | Fast | Yes | Best |
| `groq` | Free | Fast | Yes | Good |
| `ollama` | Free | Slow (your hardware) | **No — local only** | Weaker, model-dependent |

If you're deploying this for anyone to use, `groq` is the practical free
default. Keep `ollama` for offline/local development where you want zero
network calls at all.

To actually get a URL other people can open, see **`DEPLOY.md`** (Render /
Railway / Fly.io, all have free tiers, all pick up the included `Dockerfile`
automatically).

## MCP server

```bash
python -m src.mcp_server --data sample_output/synthetic_experiment.csv
```

Point a client at it, e.g. Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "verdict": {
      "command": "python",
      "args": ["-m", "src.mcp_server", "--data", "/absolute/path/to/experiment.csv"],
      "cwd": "/absolute/path/to/verdict"
    }
  }
}
```

## What this demonstrates

- **Statistical rigor**: z-tests, t-tests, power/MDE, SRM detection, cohort
  cuts — the checks a real experimentation platform runs, not just a
  `scipy.stats.ttest_ind` call.
- **LLM tool-calling / agentic loops**: multi-turn Claude API tool use with
  a real stop condition and tool-result feedback loop.
- **Guardrails**: a concrete, inspectable check against LLM hallucination
  in a numeric-reporting context — the failure mode that matters most in
  analytics.
- **MCP**: the analysis tools exposed as an MCP server, not just consumed
  through one.
- **API/service design**: the same stats+guardrail pipeline reused behind a
  FastAPI service (`webapp/`), containerized, with a deliberate cost-control
  decision (cached compute, gated live-LLM endpoint, rate-limited chat)
  rather than naively calling a paid API per page view or per question.
- **Conversational tool-calling**: a chat layer (`src/chat_agent.py`) that
  answers arbitrary follow-up questions by calling the same tools on demand
  — the harder, more realistic version of tool-calling than a fixed
  five-step sequence.
- **Engineering hygiene**: pure functions separated from LLM orchestration,
  pytest coverage on the stats engine and guardrails, a demo mode that
  doesn't require credentials to evaluate.

## Notes / next steps

- `agent.py` uses `claude-sonnet-5` — check
  [docs.claude.com](https://docs.claude.com/en/docs/about-claude/models)
  for the current model lineup before running live.
- The guardrail's number-matching is intentionally simple (regex +
  tolerance matching against a flattened ledger) — good enough to catch
  invented statistics, not a general-purpose hallucination detector.
- Natural extensions: sequential/always-valid testing instead of a single
  fixed-horizon test, novelty-effect detection over time (not just across
  cohorts), Slack delivery of the report via the MCP server.
