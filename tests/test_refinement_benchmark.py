"""Verify the saved comparisons behind the six-board guide."""

from itertools import combinations, product
import json
from pathlib import Path

from scripts.benchmark_refinement import BOARDS, METHODS


def test_refinement_benchmark_covers_every_board_and_seed():
    rows = json.loads(Path("scripts/data/refinement_benchmark.json").read_text())
    assert sorted((row["board"], row["seed"]) for row in rows) == sorted(
        product(BOARDS, (731, 732))
    )
    changed = []
    for row in rows:
        assert set(row["methods"]) == set(METHODS)
        for method in row["methods"].values():
            assert method["promoted"]
            assert method["validation"]["games"] == 200
            assert sum(trial["games"] for trial in method["trials"]) == 50
        for old, new in combinations(METHODS, 2):
            match = row["matches"][f"{new}_vs_{old}"]
            if match["status"] == "identical":
                assert match["games"] == 0 and match["win_share"] == 0.5
            else:
                assert match["games"] == 400 and match["capped"] == 0
                changed.append(
                    (row["board"], row["seed"], new, old, match["win_share"])
                )
    assert changed == [
        ("butcher_sentry", 731, "default", method, 0.6525)
        for method in ("original", "spare", "diverse")
    ]
