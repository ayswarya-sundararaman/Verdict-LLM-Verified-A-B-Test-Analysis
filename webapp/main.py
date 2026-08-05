"""
webapp/main.py
FastAPI server backed by a database (SQLite by default, Postgres via
DATABASE_URL — see src/db.py). Every insert (single event or a simulated
batch) triggers an immediate recompute, so the cached stats/narrative/
guardrail state is always current as of the last write. The frontend
polls /api/metrics + /api/summary on an interval so open browser tabs
pick up new data without a manual refresh.

Endpoints:
  GET  /                          -> dashboard HTML
  GET  /api/metrics               -> cached stats (SRM, conversion, revenue, cohorts, ledger)
  GET  /api/summary               -> cached AI narrative + guardrail result
  POST /api/events                -> insert ONE real event, recompute, return new state
  POST /api/events/simulate       -> insert N synthetic events at once, recompute
  POST /api/refresh?live=true     -> recompute using the real Anthropic API for the narrative
                                      (requires X-Admin-Token if DASHBOARD_ADMIN_TOKEN is set)

Run:
  uvicorn webapp.main:app --reload --port 8000
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db
from src.tools import Toolbox
from src.agent import run_agent_demo, run_agent
from src.chat_agent import run_chat_turn
from src.ollama_chat_agent import run_chat_turn_ollama, check_ollama_available
from src.groq_chat_agent import run_chat_turn_groq, check_groq_available
from src.guardrails import check_narrative

load_dotenv()

APP_DIR = Path(__file__).resolve().parent
ADMIN_TOKEN = os.environ.get("DASHBOARD_ADMIN_TOKEN")  # unset = refresh is open (local dev)
EXPERIMENT_NAME = os.environ.get("EXPERIMENT_NAME", "Checkout Redesign — A/B Test Results")
CHAT_PROVIDER = os.environ.get("CHAT_PROVIDER", "anthropic").lower()  # "anthropic" | "ollama" | "groq"

app = FastAPI(title="Verdict")

engine = db.get_engine()
_state: dict = {}  # in-memory cache — recomputed on writes, not on every GET


def _compute(use_live_llm: bool = False) -> dict:
    df = db.load_events_df(engine)
    toolbox = Toolbox(df)

    if use_live_llm and os.environ.get("ANTHROPIC_API_KEY"):
        narrative = run_agent(toolbox)
        mode = "live"
    else:
        narrative = run_agent_demo(toolbox)
        mode = "demo"

    guardrail = check_narrative(narrative, toolbox.ledger)
    metrics = {entry["tool"]: entry["result"] for entry in toolbox.ledger}

    return {
        "experiment_name": EXPERIMENT_NAME,
        "row_count": len(df),
        "metrics": metrics,
        "ledger": toolbox.ledger,
        "narrative": narrative,
        "mode": mode,
        "guardrail": guardrail.to_dict(),
    }


@app.on_event("startup")
def _startup():
    db.init_db(engine)
    seeded = db.seed_if_empty(engine)
    _state.update(_compute(use_live_llm=False))
    if seeded:
        print(f"Seeded empty database with {_state['row_count']} starter rows.", file=sys.stderr)


@app.get("/api/metrics")
def get_metrics():
    return {
        "experiment_name": _state["experiment_name"],
        "row_count": _state["row_count"],
        "metrics": _state["metrics"],
        "ledger": _state["ledger"],
    }


@app.get("/api/summary")
def get_summary():
    return {
        "narrative": _state["narrative"],
        "mode": _state["mode"],
        "guardrail": _state["guardrail"],
    }


class NewEvent(BaseModel):
    group: str = Field(..., description="'control' or 'treatment'")
    converted: int = Field(..., ge=0, le=1)
    revenue: float = Field(0.0, ge=0)
    cohort_week: int | None = Field(None, ge=1, le=52)
    signup_day: int | None = Field(None, ge=0, le=364)

    @field_validator("group")
    @classmethod
    def _validate_group(cls, v: str) -> str:
        if v not in ("control", "treatment"):
            raise ValueError("group must be 'control' or 'treatment'")
        return v


@app.post("/api/events")
def add_event(event: NewEvent):
    """Insert one real row (e.g. from your app's signup/purchase webhook) and
    recompute immediately — this is the 'new user -> numbers update' path."""
    row = db.insert_event(
        engine,
        group=event.group,
        converted=event.converted,
        revenue=event.revenue,
        cohort_week=event.cohort_week,
        signup_day=event.signup_day,
    )
    _state.update(_compute(use_live_llm=False))
    return {"inserted": row, "row_count": _state["row_count"]}


@app.post("/api/events/simulate")
def simulate_events(n: int = 50, treatment_probability: float = 0.5):
    """Demo helper: insert n synthetic users at once (e.g. for the dashboard's
    'Simulate signups' button) and recompute. Not meant for production traffic."""
    if n > 5000:
        raise HTTPException(status_code=400, detail="n capped at 5000 per call")
    inserted = db.bulk_insert_synthetic(engine, n, treatment_probability=treatment_probability)
    _state.update(_compute(use_live_llm=False))
    return {"inserted": inserted, "row_count": _state["row_count"]}


def _check_admin(x_admin_token: str | None):
    if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-Token")


@app.post("/api/refresh")
def refresh(live: bool = False, x_admin_token: str | None = Header(default=None)):
    if live:
        _check_admin(x_admin_token)  # only the paid path requires a token
    _state.update(_compute(use_live_llm=live))
    return {"status": "refreshed", "mode": _state["mode"], "row_count": _state["row_count"]}


# ---------- AI assistant (chat) ----------
# Unlike /api/refresh?live=true, this is meant for any visitor to use when
# the owner has opted into live mode by setting ANTHROPIC_API_KEY — so it
# is NOT behind the admin token. The safeguard here is a per-IP rate limit
# instead, since gating it behind a shared secret would defeat the point.

CHAT_RATE_LIMIT = int(os.environ.get("CHAT_RATE_LIMIT_PER_10MIN", "8"))
CHAT_RATE_WINDOW_SECONDS = 600
CHAT_HISTORY_MAX_MESSAGES = 20  # cap per-session context so token usage stays bounded

_chat_sessions: dict[str, list[dict]] = {}
_rate_limit_hits: dict[str, list[float]] = {}


def _check_chat_rate_limit(client_ip: str) -> None:
    now = time.time()
    hits = _rate_limit_hits.setdefault(client_ip, [])
    hits[:] = [t for t in hits if now - t < CHAT_RATE_WINDOW_SECONDS]
    if len(hits) >= CHAT_RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit: max {CHAT_RATE_LIMIT} questions per 10 minutes. Try again shortly.",
        )
    hits.append(now)


class ChatRequest(BaseModel):
    conversation_id: str = Field(..., min_length=1, max_length=128)
    question: str = Field(..., min_length=1, max_length=500)


@app.get("/api/chat/status")
def chat_status():
    if CHAT_PROVIDER == "ollama":
        result = check_ollama_available()
        return {"available": result["available"], "provider": "ollama", "reason": result["reason"]}
    if CHAT_PROVIDER == "groq":
        result = check_groq_available()
        return {"available": result["available"], "provider": "groq", "reason": result["reason"]}
    return {
        "available": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "provider": "anthropic",
        "reason": None,
    }


@app.post("/api/chat")
def chat(body: ChatRequest, request: Request):
    if CHAT_PROVIDER == "ollama":
        status = check_ollama_available()
        if not status["available"]:
            return {"available": False, "answer": status["reason"], "guardrail": None}

        client_ip = request.client.host if request.client else "unknown"
        _check_chat_rate_limit(client_ip)  # cheap to keep even though it's free/local

        df = db.load_events_df(engine)
        toolbox = Toolbox(df)
        history = _chat_sessions.get(body.conversation_id, [])
        answer, updated_history = run_chat_turn_ollama(toolbox, history, body.question)
        _chat_sessions[body.conversation_id] = updated_history[-CHAT_HISTORY_MAX_MESSAGES:]

        guardrail = check_narrative(answer, toolbox.ledger)
        return {"available": True, "answer": answer, "guardrail": guardrail.to_dict()}

    if CHAT_PROVIDER == "groq":
        status = check_groq_available()
        if not status["available"]:
            return {"available": False, "answer": status["reason"], "guardrail": None}

        client_ip = request.client.host if request.client else "unknown"
        _check_chat_rate_limit(client_ip)

        df = db.load_events_df(engine)
        toolbox = Toolbox(df)
        history = _chat_sessions.get(body.conversation_id, [])
        answer, updated_history = run_chat_turn_groq(toolbox, history, body.question)
        _chat_sessions[body.conversation_id] = updated_history[-CHAT_HISTORY_MAX_MESSAGES:]

        guardrail = check_narrative(answer, toolbox.ledger)
        return {"available": True, "answer": answer, "guardrail": guardrail.to_dict()}

    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {
            "available": False,
            "answer": (
                "The AI assistant needs a live Anthropic API key, which isn't "
                "configured on this deployment — ask the dashboard owner to set "
                "ANTHROPIC_API_KEY to enable it. The metrics above are still real, "
                "just not chattable yet."
            ),
            "guardrail": None,
        }

    client_ip = request.client.host if request.client else "unknown"
    _check_chat_rate_limit(client_ip)

    # always answer against the current data, not the cached _state snapshot
    df = db.load_events_df(engine)
    toolbox = Toolbox(df)

    history = _chat_sessions.get(body.conversation_id, [])
    answer, updated_history = run_chat_turn(toolbox, history, body.question)
    _chat_sessions[body.conversation_id] = updated_history[-CHAT_HISTORY_MAX_MESSAGES:]

    guardrail = check_narrative(answer, toolbox.ledger)

    return {"available": True, "answer": answer, "guardrail": guardrail.to_dict()}


# static assets + dashboard page (mounted last so /api/* above takes priority)
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")


@app.get("/")
def index():
    return FileResponse(str(APP_DIR / "static" / "index.html"))
