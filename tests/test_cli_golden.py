"""Golden-master tests: the CLI's observable behaviour, scenario by scenario.

See tests/golden/scenarios.py for what the transcripts are and how they were
recorded.
"""
import json
from pathlib import Path

import pytest

from tests.golden.scenarios import SCENARIOS, run_scenario

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = json.loads((ROOT / "tests" / "golden" / "cli_transcripts.json").read_text(encoding="utf-8"))


def test_every_scenario_has_a_recorded_transcript():
    assert set(SCENARIOS) == set(GOLDEN)


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_cli_matches_golden_transcript(name):
    actual = run_scenario(ROOT / "main.py", SCENARIOS[name])
    expected = GOLDEN[name]
    assert len(actual) == len(expected)
    for i, (got, want) in enumerate(zip(actual, expected)):
        assert got == want, f"{name} step {i} (`{want['cmd']}`) differs from golden"
