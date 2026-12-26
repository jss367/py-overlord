"""Evaluate the frozen blind recommendation and check the earlier plan's purchases."""

import json
from pathlib import Path
import runpy

from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.search import run_seed_base
from dominion.simulation.strategy_battle import StrategyBattle
from scripts.search_baron import BOARD, make


def main():
    folder = Path(".context/baron-blind")
    record = json.loads((folder / "result.json").read_text())
    assert record["blind"] and record["board"] == "boards/baron_crossroads.txt"
    winner = runpy.run_path(str(folder / "strategy.py"))["create_recommendation"]()
    baron = make("G l B2 S X3")
    opponents = {
        "Earlier Baron plan": baron,
        "Skip Baron": make("G l2 S"),
        "Add Crossroads": make("G l2 B2 S X3"),
        "Distant Lands and Smithy": make("G d s1 S X2"),
    }
    omissions = {
        "Baron": make("G l S X3"),
        "Crossroads": make("G l B2 S"),
        "Laboratory": make("G B2 S X3"),
    }
    result = {
        key: record[key]
        for key in ("seed", "search_games", "recommended", "validation")
    }
    with StrategyBattle(board_config=BOARD, workers=12, log_frequency=0) as battle:
        for key, left, rivals, offset in (
            ("blind", winner, opponents, 7_500_000),
            ("omissions", baron, omissions, 8_500_000),
        ):
            seed = run_seed_base(record["seed"]) + offset
            matches = play_matches(
                battle,
                [(left, r) for r in rivals.values()],
                first_seed=seed,
                pairs=1000,
            )
            result[key] = {}
            for name, match in zip(rivals, matches, strict=True):
                if match.capped:
                    raise RuntimeError("Capped game in comparison")
                row = verdict(match)
                row.update(
                    seed=seed, wins=round(row["games"] * match.share - match.ties / 2)
                )
                result[key][name] = row
                print(name, row, flush=True)
    Path("scripts/data/baron_blind.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
