"""
mcp_server.py
Exposes the exact same statistical tools used by agent.py as an MCP server,
so any MCP client (Claude Desktop, Claude Code, a teammate's agent) can run
this experiment's analysis directly instead of going through this repo's
own CLI. This is the same Toolbox from tools.py underneath — the MCP layer
is just a different transport for the same functions.

Run directly for local/stdio use:
    python -m src.mcp_server --data sample_output/synthetic_experiment.csv

Then point an MCP client's config at this command. See README for a
Claude Desktop config example.
"""

from __future__ import annotations

import argparse
import sys

try:
    from mcp.server.mcpserver import MCPServer  # current SDK (>=2.0)
except ImportError:  # pragma: no cover - older SDK fallback
    from mcp.server.fastmcp import FastMCP as MCPServer

from .data_gen import load_experiment_csv, generate_ab_test_data
from .tools import Toolbox

server = MCPServer(
    "verdict",
    instructions=(
        "Tools for analyzing a loaded A/B test experiment: significance "
        "tests, sample ratio mismatch checks, minimum detectable effect, "
        "and cohort segmentation. Always run check_sample_ratio_mismatch "
        "before trusting other results."
    ),
)

_toolbox: Toolbox | None = None  # set in main() once data is loaded


def _require_toolbox() -> Toolbox:
    if _toolbox is None:
        raise RuntimeError("No experiment data loaded. Start the server via main().")
    return _toolbox


@server.tool()
def run_conversion_test() -> dict:
    """Two-proportion z-test on control vs treatment conversion rate."""
    return _require_toolbox().execute("run_conversion_test", {})


@server.tool()
def run_revenue_test() -> dict:
    """Welch's t-test on control vs treatment revenue per user."""
    return _require_toolbox().execute("run_revenue_test", {})


@server.tool()
def check_sample_ratio_mismatch(expected_ratio: float = 0.5) -> dict:
    """Chi-square check for sample ratio mismatch between groups."""
    return _require_toolbox().execute(
        "check_sample_ratio_mismatch", {"expected_ratio": expected_ratio}
    )


@server.tool()
def compute_minimum_detectable_effect(power: float = 0.8) -> dict:
    """Minimum relative lift detectable at current sample size."""
    return _require_toolbox().execute("compute_minimum_detectable_effect", {"power": power})


@server.tool()
def segment_by_cohort(metric: str) -> dict:
    """Per-cohort lift breakdown. metric must be 'converted' or 'revenue'."""
    return _require_toolbox().execute("segment_by_cohort", {"metric": metric})


def main() -> None:
    global _toolbox
    parser = argparse.ArgumentParser(description="Run the A/B test MCP server")
    parser.add_argument(
        "--data", help="Path to experiment CSV. Omit to use synthetic demo data."
    )
    args = parser.parse_args()

    df = load_experiment_csv(args.data) if args.data else generate_ab_test_data()
    _toolbox = Toolbox(df)

    print(f"Loaded {len(df)} rows. Starting MCP server on stdio...", file=sys.stderr)
    server.run()


if __name__ == "__main__":
    main()
