"""
db.py
Thin database layer for the dashboard. One append-only table
(experiment_events) — every row is one user's outcome. Works against
SQLite (default, zero setup) or Postgres (set DATABASE_URL) with no code
changes, since it's plain SQLAlchemy Core, not raw SQL per-dialect.

This is intentionally separate from src/data_gen.py's CSV path — the CLI
(cli.py) still works exactly as before, untouched. Only the webapp reads
from here.
"""

from __future__ import annotations

import os
import random
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import (
    create_engine,
    text,
    MetaData,
    Table,
    Column,
    Integer,
    Float,
    String,
    DateTime,
)

DEFAULT_URL = "sqlite:///./data/experiment.db"


def get_engine():
    url = os.environ.get("DATABASE_URL", DEFAULT_URL)
    if url.startswith("sqlite:///./"):
        os.makedirs("data", exist_ok=True)
    # Render/Heroku-style URLs sometimes use postgres:// — SQLAlchemy 2.x wants postgresql://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return create_engine(url, future=True)


_metadata = MetaData()

events_table = Table(
    "experiment_events",
    _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(64), nullable=False),
    Column("group_name", String(16), nullable=False),  # "group" is a reserved word in SQL
    Column("converted", Integer, nullable=False),
    Column("revenue", Float, nullable=False),
    Column("cohort_week", Integer, nullable=False),
    Column("signup_day", Integer, nullable=False),
    Column("created_at", DateTime, nullable=False),
)


def init_db(engine) -> None:
    _metadata.create_all(engine)


def count_events(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM experiment_events")).scalar_one()


def insert_event(
    engine,
    group: str,
    converted: int,
    revenue: float,
    cohort_week: int | None = None,
    signup_day: int | None = None,
    user_id: str | None = None,
) -> dict:
    if group not in ("control", "treatment"):
        raise ValueError("group must be 'control' or 'treatment'")

    row = {
        "user_id": user_id or f"{group[:1]}_{random.randint(10_000_000, 99_999_999)}",
        "group_name": group,
        "converted": int(bool(converted)),
        "revenue": float(revenue),
        "cohort_week": cohort_week if cohort_week is not None else random.randint(1, 4),
        "signup_day": signup_day if signup_day is not None else random.randint(0, 27),
        "created_at": datetime.now(timezone.utc),
    }
    with engine.begin() as conn:
        conn.execute(events_table.insert().values(**row))
    return row


def bulk_insert_synthetic(
    engine,
    n: int,
    control_rate: float = 0.084,
    treatment_lift: float = 0.12,
    treatment_probability: float = 0.5,
) -> int:
    """Insert n new synthetic users (randomly split, not alternating — so
    imbalance/SRM can occur naturally, or be forced via treatment_probability),
    respecting the same ground-truth lift used elsewhere in the project."""
    rows = []
    now = datetime.now(timezone.utc)
    for _ in range(n):
        group = "treatment" if random.random() < treatment_probability else "control"
        rate = control_rate * (1 + treatment_lift) if group == "treatment" else control_rate
        converted = 1 if random.random() < rate else 0
        revenue = round(random.gauss(42, 18), 2) if converted else 0.0
        rows.append(
            {
                "user_id": f"{group[:1]}_{random.randint(10_000_000, 99_999_999)}",
                "group_name": group,
                "converted": converted,
                "revenue": max(revenue, 0.0),
                "cohort_week": random.randint(1, 4),
                "signup_day": random.randint(0, 27),
                "created_at": now,
            }
        )
    with engine.begin() as conn:
        conn.execute(events_table.insert(), rows)
    return len(rows)


def load_events_df(engine) -> pd.DataFrame:
    df = pd.read_sql(text("SELECT * FROM experiment_events"), engine)
    return df.rename(columns={"group_name": "group"})


def seed_if_empty(engine, n_control: int = 2500, n_treatment: int = 2500) -> bool:
    """First-run convenience: populate an empty DB with a starter dataset so
    the dashboard isn't blank. Returns True if it seeded, False if data already existed."""
    if count_events(engine) > 0:
        return False
    bulk_insert_synthetic(engine, n_control + n_treatment)
    return True
