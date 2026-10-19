"""Copy tests/workflows/scenarios.json into the n8n scenario runner export.

The runner workflow cannot read repo files, so its Load Scenario Pack node carries the pack as a
`const PACK = {...};` line. This script rewrites that line from scenarios.json, and
test_workflow_exports.py fails whenever the two differ. After running it, re-import the runner
export into n8n so the instance runs the same pack.

Usage:
    python3 tests/workflows/sync_runner_pack.py           # rewrite the runner export
    python3 tests/workflows/sync_runner_pack.py --check   # exit 1 if the export is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios.json"
RUNNER = HERE.parents[1] / "workflows" / "shopnest-hq05-scenario-runner.json"
NODE = "Load Scenario Pack"
PREFIX = "const PACK = "


def pack_line(pack: dict) -> str:
    return PREFIX + json.dumps(pack, ensure_ascii=False, separators=(",", ":")) + ";"


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy scenarios.json into the n8n scenario runner export.")
    parser.add_argument("--check", action="store_true", help="only report whether the export is in sync")
    args = parser.parse_args()

    pack = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    wf = json.loads(RUNNER.read_text(encoding="utf-8"))
    node = next(n for n in wf["nodes"] if n["name"] == NODE)
    lines = node["parameters"]["jsCode"].split("\n")
    idx = next(i for i, line in enumerate(lines) if line.startswith(PREFIX))
    label = f"{pack['pack']}, {len(pack['scenarios'])} scenarios"
    if lines[idx] == pack_line(pack):
        print(f"{RUNNER.name} already embeds {SCENARIOS.name} ({label})")
        return 0
    if args.check:
        print(f"{RUNNER.name} is stale; run: python3 tests/workflows/sync_runner_pack.py", file=sys.stderr)
        return 1
    lines[idx] = pack_line(pack)
    node["parameters"]["jsCode"] = "\n".join(lines)
    RUNNER.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {label} into {RUNNER.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
