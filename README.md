# Verdict

**An LLM agent for A/B test read-outs that verifies its own numbers before you ever have to.**

Most "LLM + analytics" tools either let a model free-associate over your experiment data and hope the numbers it states are right, or run the statistics separately and paste an LLM-written paragraph on top with no link between the two. Verdict closes that gap: the model is only allowed to state numbers it got from a real tool call, and a guardrail layer checks its final answer against those tool results before it ever reaches you.

Built around one experiment: a checkout flow redesign, control vs. treatment, measured on conversion rate and revenue per user.

---

## Why this exists

The single biggest risk of using an LLM to summarize data is that it sounds equally confident whether it's right or making something up. Verdict is built around one rule, enforced in code rather than just asked for in a prompt: **every specific number in an AI-generated answer must trace back to an actual statistical calculation.** If it doesn't, the guardrail flags it — visibly, not silently.

## What it verifies

1. **Data quality, first** — a Sample Ratio Mismatch (SRM) check confirms the control/treatment split is what it should be. If assignment itself is broken, every downstream number is suspect, so this runs before anything else, in both the executive summary and the chat assistant's system prompt.
2. **The AI's own claims** — after the model writes an answer (the executive summary, or a chat response), every number in that text gets extracted and checked against a ledger of real tool-call results. A number that doesn't trace to anything real gets flagged as **unverified**, not silently accepted.

## Architecture

```mermaid
flowchart LR
    A[Experiment data<br/>DB or CSV] --> B[Toolbox<br/>stats_engine.py]
    B <--> C[LLM agent<br/>tool-calling loop]
    C --> D[Narrative / chat answer]
    B -.ground truth ledger.-> E[Guardrail check<br/>guardrails.py]
    D --> E
    E --> F[Dashboard / CLI report]
    B --> G[MCP server<br/>same tools, any MCP client]
```

| Layer | File(s) | What it does |
|---|---|---|
| Statistics | `src/stats_engine.py` | Two-proportion z-test, Welch's t-test, SRM chi-square check, minimum detectable effect, cohort breakdown. Pure functions, no LLM, fully unit-tested. |
| Tools | `src/tools.py` | Wraps the stats as LLM tool schemas; logs every call + result to a ledger — the ground truth the guardrail checks against. |
| Executive summary agent | `src/agent.py` | Multi-turn tool-calling loop producing a PM-ready summary. Live (Claude API) or free scripted `--demo` mode. |
| Chat assistant | `src/chat_agent.py`, `src/groq_chat_agent.py`, `src/ollama_chat_agent.py` | Free-form follow-up Q&A, same tools called on demand. Three interchangeable backends — see below. |
| Guardrails | `src/guardrails.py` | Extracts every number from an LLM answer, checks it against the ledger, flags unverified claims and policy violations (e.g. recommending "ship" despite a detected SRM). |
| Database | `src/db.py` | SQLite by default, Postgres via `DATABASE_URL` — same code either way. Append-only events table. |
| Dashboard | `webapp/` | FastAPI + custom HTML/CSS/JS. Live metrics, cohort chart, verification seal, chat panel, auto-refreshing. |
| MCP server | `src/mcp_server.py` | Same five tools, usable from Claude Desktop, Claude Code, or any MCP client — not just this app. |

## Choosing a chat provider

| Provider | Cost | Speed | Works when deployed? | Tool-calling reliability |
|---|---|---|---|---|
| `anthropic` | Paid per question | Fast | Yes | Best |
| `groq` | Free | Fast | Yes | Good (occasional retryable quirk, handled automatically) |
| `ollama` | Free | Slow (your hardware) | **No — local only** | Weaker, model-dependent |

Set with one env var: `CHAT_PROVIDER=anthropic|groq|ollama`. Full setup for each is in the sections below.

## Quickstart

```bash
python -m pip install -r requirements.txt

# No API key needed — free scripted narrative through the real stats engine:
python cli.py --demo

# Simulate a broken experiment and watch the guardrail catch it:
python cli.py --demo --srm-bias 0.15

# Run the dashboard:
uvicorn webapp.main:app --reload --port 8000
# → http://127.0.0.1:8000

# Run the tests:
pytest tests/ -v
```

## The dashboard

`webapp/` is a live, database-backed dashboard, not a static report:

- **Seeded automatically** on first run (SQLite by default, `data/experiment.db`)
- **"Simulate new signups"** button inserts synthetic events and recomputes everything immediately
- **Auto-refreshing** — polls every 8s, so any open tab picks up new data without a manual reload
- **Verification seal** — green/red badge showing whether the current summary's numbers all traced back to real tool results
- **Ask the Assistant** — chat panel for follow-up questions, guardrail-checked the same way

### Free, cloud-hosted chat (Groq) — recommended for a deployed dashboard

```
CHAT_PROVIDER=groq
GROQ_API_KEY=gsk_...   # free at console.groq.com, no card
```

### Local, zero-network chat (Ollama)

```
CHAT_PROVIDER=ollama
OLLAMA_MODEL=qwen3      # ollama pull qwen3 first
```
Only works when you're running the dashboard yourself — Ollama talks to `localhost`, which a deployed server can't reach.

### Live Claude chat

```
CHAT_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```
Costs money per question — the safe default is to leave this unset, which keeps the dashboard's executive summary on free demo mode with the chat panel visible but inert.

## Deployment

See **`DEPLOY.md`** for the full walkthrough — Render, Railway, or Fly.io, all free-tier, all auto-detect the included `Dockerfile`. Covers protecting your API costs (`DASHBOARD_ADMIN_TOKEN` gating the paid live-refresh path) and getting persistent storage (Neon's permanent free Postgres tier, since Render's own free disk is ephemeral).

## MCP server

```bash
python -m src.mcp_server --data path/to/experiment.csv
```
Point any MCP client at it — Claude Desktop config example in `DEPLOY.md`.

## Testing

31 tests, all mocked — no real API calls, no Ollama install, no cost to run:

```bash
pytest tests/ -v
```

Covers the stats engine, the guardrail logic (including a deliberately hallucinated-number case and an SRM-but-recommends-ship policy violation case), and all three chat backends — including retry behavior for Groq's known intermittent malformed-tool-call quirk.

## What this demonstrates

- **Statistical rigor** — z-tests, t-tests, power/MDE, SRM detection, cohort cuts — the checks a real experimentation platform runs, not a single `scipy.stats.ttest_ind` call.
- **LLM tool-calling / agentic loops** — multi-turn tool use with a real stop condition, tool-result feedback, and provider-agnostic design (Anthropic, Groq, Ollama behind one interface).
- **Guardrails against hallucination** — a concrete, inspectable check in the exact context where it matters most: numeric claims that drive a real decision.
- **MCP** — tools exposed as a server, not just consumed through one.
- **API/service design** — cached compute, a rate-limited chat endpoint, a cost-gated live-LLM path, containerized and deployed — not naive per-request paid API calls.

## Notes

- Data is synthetic (`src/data_gen.py` bakes in a known ~12% conversion lift and 5% revenue lift so there's a real effect to detect). Point `--data` or `EXPERIMENT_CSV` at a real export and the same pipeline runs on real numbers.
- Model names (`claude-sonnet-5`, `llama-3.3-70b-versatile`) may drift — check current options at [docs.claude.com](https://docs.claude.com) and [console.groq.com](https://console.groq.com) before relying on this in production.
