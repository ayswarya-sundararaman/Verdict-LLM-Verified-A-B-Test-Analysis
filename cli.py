"""
cli.py
End-to-end pipeline: load/generate experiment data -> agentic LLM analysis
(real API or --demo) -> guardrail check -> markdown report.

Usage:
    python cli.py --demo                       # no API key needed
    python cli.py                               # uses ANTHROPIC_API_KEY
    python cli.py --data path/to/experiment.csv
    python cli.py --srm-bias 0.15               # simulate a broken experiment
"""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from src.data_gen import generate_ab_test_data, load_experiment_csv
from src.tools import Toolbox
from src.agent import run_agent, run_agent_demo
from src.guardrails import check_narrative
from src.report import build_markdown_report


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="LLM-powered A/B test analyzer")
    parser.add_argument("--data", help="Path to a real experiment CSV")
    parser.add_argument(
        "--demo", action="store_true", help="Run without calling the Anthropic API"
    )
    parser.add_argument(
        "--srm-bias",
        type=float,
        default=0.0,
        help="Synthetic data only: fraction to under-allocate treatment, to "
        "simulate a sample ratio mismatch (e.g. 0.15)",
    )
    parser.add_argument("--out", default="sample_output/report.md")
    args = parser.parse_args()

    if args.data:
        df = load_experiment_csv(args.data)
    else:
        df = generate_ab_test_data(srm_bias=args.srm_bias)

    toolbox = Toolbox(df)

    use_demo = args.demo or not os.environ.get("ANTHROPIC_API_KEY")
    if use_demo and not args.demo:
        print(
            "No ANTHROPIC_API_KEY found — falling back to --demo mode.",
            file=sys.stderr,
        )

    mode = "demo (scripted, no API)" if use_demo else f"live ({run_agent.__module__})"
    narrative = run_agent_demo(toolbox) if use_demo else run_agent(toolbox)

    guardrail_report = check_narrative(narrative, toolbox.ledger)

    report_md = build_markdown_report(narrative, toolbox, guardrail_report, mode)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        f.write(report_md)

    print(report_md)
    print(f"\n--- report written to {args.out} ---", file=sys.stderr)


if __name__ == "__main__":
    main()
