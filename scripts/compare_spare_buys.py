"""Compare the two exported blind recommendations on unused shuffles."""

import json
from pathlib import Path
import runpy

from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.search import run_seed_base
from dominion.simulation.strategy_battle import StrategyBattle
from scripts.search_baron import BOARD


def summary(record):
    return {
        "seed": record["seed"],
        "search_games": record["search_games"],
        "winner": record["challenger"],
        "refinement": record["refinement"],
        "trials": [
            stage
            for stage in record["stages"]
            if stage["stage"] in ("Explore", "Develop")
        ],
        "standings": record["playoff"]["standings"],
        "validation": record["validation"],
        "promoted": record["promoted"],
    }


def main():
    folder = Path(".context/baron-spare-buys")
    data = Path("scripts/data")
    previous = json.loads((data / "baron_blind_search.json").read_text())
    current = json.loads((folder / "result.json").read_text())
    repeat = json.loads(Path(".context/baron-spare-repeat/result.json").read_text())
    for key in ("blind", "board", "search_games", "validation_pairs", "spare_buys"):
        if repeat[key] != current[key]:
            raise ValueError(f"Repeat settings differ for {key}")
    if (
        not current["spare_buys"]
        or not current["blind"]
        or repeat["seed"] == current["seed"]
    ):
        raise ValueError("Expected independent blind runs with spare buys")
    for key in ("seed", "blind", "board", "search_games", "validation_pairs"):
        if previous[key] != current[key]:
            raise ValueError(f"Search settings differ for {key}")
    if previous["stages"][:3] != current["stages"][:3]:
        raise ValueError("Searches diverged before adaptive refinement")
    old = runpy.run_path(str(data / "baron_blind_strategy.py"))[
        "create_recommendation"
    ]()
    new = runpy.run_path(str(folder / "strategy.py"))["create_recommendation"]()
    seed = run_seed_base(current["seed"]) + 7_800_000
    with StrategyBattle(board_config=BOARD, workers=12, log_frequency=0) as battle:
        (match,) = play_matches(battle, [(new, old)], first_seed=seed, pairs=1000)
    if match.capped:
        raise RuntimeError("Incomplete comparison")
    result = dict(first_seed=seed, **verdict(match))
    print(result)
    (data / "baron_spare_buys.json").write_text(
        json.dumps(
            dict(
                original_seed=summary(current),
                repeat=summary(repeat),
                against_previous=result,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
