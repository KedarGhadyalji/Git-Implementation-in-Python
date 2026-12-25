"""Re-record golden transcripts:  python tests/golden/record.py --entry <main.py>

Only do this deliberately (see scenarios.py docstring) and review the diff.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenarios import SCENARIOS, run_scenario  # noqa: E402

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=HERE / "cli_transcripts.json")
    ap.add_argument("--only", nargs="*", help="re-record just these scenarios")
    a = ap.parse_args()
    data = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() and a.only else {}
    for name, steps in SCENARIOS.items():
        if a.only and name not in a.only:
            continue
        data[name] = run_scenario(a.entry.resolve(), steps)
        print(f"recorded {name}: {len(data[name])} transcript entries")
    a.out.write_bytes((json.dumps(data, indent=1, sort_keys=True) + "\n").encode("utf-8"))
