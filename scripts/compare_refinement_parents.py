"""Run the same blind search with two and three parents, then compare on fresh pairs."""

import argparse
import json
from pathlib import Path
import runpy

from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.boards.loader import load_board
from dominion.search import run, run_seed_base
from dominion.simulation.strategy_battle import StrategyBattle

CASES = [
    ("calibration/first_game", 503, 3000, 250),
    ("butcher_sentry", 504, 3000, 250),
    ("baron_crossroads", 502, 10000, 1000),
    ("baron_crossroads", 501, 10000, 1000),
]


def compare(root, case, workers, reuse):
    name, seed, games, pairs = case
    board = f"boards/{name}.txt"
    row = dict(board=name, seed=seed, search_games=games)
    openings = None
    players = []
    for mode in ("two", "three"):
        folder = root / f"{mode}-{seed}"
        if not reuse or not (folder / "result.json").exists():
            run(
                board,
                folder,
                blind=True,
                seed=seed,
                workers=workers,
                search_games=games,
                validation_pairs=pairs,
                diverse_parents=mode == "three",
            )
        record = json.loads((folder / "result.json").read_text())
        if not (
            record["board"] == board
            and record["blind"]
            and record["seed"] == seed
            and record["search_games"] == games
            and record["validation_pairs"] == pairs
            and record["spare_buys"]
            and record.get("diverse_parents", False) == (mode == "three")
        ):
            raise ValueError(f"Unexpected configuration in {folder}")
        if openings is not None and openings != record["stages"][:3]:
            raise ValueError("Searches diverged before parent selection")
        openings = record["stages"][:3]
        row[mode] = dict(
            refinement=record["refinement"],
            selected=record["challenger"],
            promoted=record["promoted"],
            validation=record["validation"],
            trials=[
                s for s in record["stages"] if s["stage"] in ("Explore", "Develop")
            ],
        )
        players.append(
            runpy.run_path(str(folder / "strategy.py"))["create_recommendation"]()
        )
    row["first_seed"] = run_seed_base(seed) + 7_900_000
    with StrategyBattle(
        board_config=load_board(board), workers=workers, log_frequency=0
    ) as battle:
        (match,) = play_matches(
            battle, [(players[1], players[0])], first_seed=row["first_seed"], pairs=500
        )
    if match.capped:
        raise RuntimeError("Incomplete head-to-head")
    row["three_vs_two"] = verdict(match)
    print(name, seed, row["three_vs_two"], flush=True)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument(
        "--reuse", action="store_true", help="Reuse saved searches from this experiment"
    )
    args = parser.parse_args()
    rows = [
        compare(Path(".context/parents"), case, args.workers, args.reuse)
        for case in CASES
    ]
    Path("scripts/data/refinement_parents.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )
