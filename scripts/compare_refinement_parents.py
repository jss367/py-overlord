"""Run the same blind search with two refinement rules, then compare on fresh pairs."""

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


def compare(root, case, workers, reuse, near_ties=False):
    name, seed, games, pairs = case
    board = f"boards/{name}.txt"
    row = dict(board=name, seed=seed, search_games=games)
    openings = None
    players = []
    modes = ("three", "near") if near_ties else ("two", "three")
    for mode in modes:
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
                diverse_parents=mode != "two",
                near_ties=mode == "near",
            )
        record = json.loads((folder / "result.json").read_text())
        if not (
            record["board"] == board
            and record["blind"]
            and record["seed"] == seed
            and record["search_games"] == games
            and record["validation_pairs"] == pairs
            and record["spare_buys"]
            and record.get("near_ties", False) == (mode == "near")
            and record.get("diverse_parents", False) == (mode != "two")
        ):
            raise ValueError(f"Unexpected configuration in {folder}")
        initial = record["stages"][: 4 if near_ties else 3]
        if openings is not None and openings != initial:
            raise ValueError("Searches diverged before the rule under test")
        openings = initial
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
    if near_ties and row["three"]["trials"] == row["near"]["trials"]:
        if row["three"] != row["near"]:
            raise ValueError("Unchanged trials produced different results")
        print(name, seed, "unchanged", flush=True)
        return row
    row["first_seed"] = run_seed_base(seed) + (7_980_000 if near_ties else 7_900_000)
    with StrategyBattle(
        board_config=load_board(board), workers=workers, log_frequency=0
    ) as battle:
        (match,) = play_matches(
            battle, [(players[1], players[0])], first_seed=row["first_seed"], pairs=500
        )
    if match.capped:
        raise RuntimeError("Incomplete head-to-head")
    key = f"{modes[1]}_vs_{modes[0]}"
    row[key] = verdict(match)
    print(name, seed, row[key], flush=True)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument(
        "--reuse", action="store_true", help="Reuse saved searches from this experiment"
    )
    parser.add_argument(
        "--near-ties", action="store_true", help="Compare strict and near-tie retests"
    )
    args = parser.parse_args()
    rows = [
        compare(
            Path(".context/parents"), case, args.workers, args.reuse, args.near_ties
        )
        for case in CASES
    ]
    filename = "refinement_near_ties" if args.near_ties else "refinement_parents"
    Path(f"scripts/data/{filename}.json").write_text(json.dumps(rows, indent=2) + "\n")
