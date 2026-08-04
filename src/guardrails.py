"""
guardrails.py
Post-hoc check that every number in the LLM's narrative is traceable to a
number that actually came out of a tool call (the ledger Toolbox records).
This is the difference between "the LLM described the results" and
"the LLM invented a number that sounds right" — the second one is the
failure mode that makes LLM-written analytics summaries risky to ship
without a check like this.

Deliberately simple and inspectable: regex extraction + numeric-tolerance
matching against a flattened set of ground-truth values. Not meant to be a
general hallucination detector, just a targeted check for THIS domain
(percentages, dollar amounts, p-values, sample sizes).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


NUMBER_PATTERN = re.compile(
    r"""
    (?P<value>-?\$?\d+(?:,\d{3})*(?:\.\d+)?)   # 42, 1,234, 8.4, $42.00
    (?P<pct>%)?
    """,
    re.VERBOSE,
)


def _flatten_ledger_values(ledger: list[dict]) -> set[float]:
    values: set[float] = set()

    def _walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk(v)
        elif isinstance(obj, (int, float)):
            values.add(round(float(obj), 4))
            # also register common re-expressions of the same value
            values.add(round(float(obj) * 100, 4))       # rate -> percent
            values.add(round(float(obj) / 100, 4))       # percent -> rate
            values.add(round(abs(float(obj)), 4))        # sign-insensitive

    for entry in ledger:
        _walk(entry.get("result", {}))
    return values


def _extract_claimed_numbers(text: str) -> list[float]:
    claims = []
    for m in NUMBER_PATTERN.finditer(text):
        raw = m.group("value").replace("$", "").replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        claims.append(val)
    return claims


@dataclass
class GuardrailReport:
    total_numeric_claims: int
    unverified_claims: list[float] = field(default_factory=list)
    passed: bool = True
    policy_flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total_numeric_claims": self.total_numeric_claims,
            "unverified_claims": self.unverified_claims,
            "passed": self.passed,
            "policy_flags": self.policy_flags,
        }


def check_narrative(narrative: str, ledger: list[dict], tolerance: float = 0.02) -> GuardrailReport:
    ground_truth = _flatten_ledger_values(ledger)
    claimed = _extract_claimed_numbers(narrative)

    unverified = []
    for c in claimed:
        # skip tiny integers (turn counters, list indices, cohort ids 1-9) — too
        # noisy to be meaningful hallucination signal on their own
        if abs(c) < 10 and c == int(c):
            continue
        if not any(abs(c - g) <= max(tolerance, tolerance * abs(g)) for g in ground_truth):
            unverified.append(c)

    policy_flags = _policy_checks(narrative, ledger)

    return GuardrailReport(
        total_numeric_claims=len(claimed),
        unverified_claims=sorted(set(unverified)),
        passed=(len(unverified) == 0 and not policy_flags),
        policy_flags=policy_flags,
    )


def _policy_checks(narrative: str, ledger: list[dict]) -> list[str]:
    """Domain-specific sanity checks beyond raw number matching."""
    flags = []
    lower = narrative.lower()

    srm_entries = [e for e in ledger if e["tool"] == "check_sample_ratio_mismatch"]
    if srm_entries and srm_entries[-1]["result"].get("srm_detected"):
        if "ship" in lower and "do not ship" not in lower and "not ship" not in lower:
            flags.append(
                "SRM was detected but the narrative does not clearly recommend "
                "holding/not shipping."
            )

    conv_entries = [e for e in ledger if e["tool"] == "run_conversion_test"]
    if conv_entries:
        conv = conv_entries[-1]["result"]
        if not conv.get("significant") and re.search(
            r"\bsignificant\b(?!.{0,15}not)", lower
        ):
            # crude check: "significant" appears without a nearby negation
            if "not significant" not in lower and "non-significant" not in lower:
                flags.append(
                    "Conversion result was not statistically significant but the "
                    "narrative may be describing it as significant — verify wording."
                )

    return flags
