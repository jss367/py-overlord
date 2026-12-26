"""Matched blind searches and independent head-to-heads. Run from the project root."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
from itertools import combinations
import json
import os
from pathlib import Path
import runpy

from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.boards.loader import load_board
from dominion.search import run, run_seed_base
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.strategy_battle import StrategyBattle

BOARDS = (
    "baron_crossroads",
    "calibration/first_game",
    "festival_laboratory",
    "butcher_sentry",
    "old_witch_rabble",
    "groundskeeper_margrave",
)
METHODS = ("original", "spare", "diverse", "default")
ROOT = Path(".context/refinement-benchmark")


def case(args):
    board, seed = args
    path = f"boards/{board}.txt"
    folder = ROOT / board / str(seed)
    for method in METHODS:
        out = folder / method
        out.mkdir(parents=True, exist_ok=True)
        with (out / "log.txt").open("w") as log, redirect_stdout(log):
            result = run(
                path,
                out,
                workers=1,
                seed=seed,
                blind=True,
                search_games=1000,
                validation_pairs=100,
                spare_buys=method != "original",
                diverse_parents=method == "default",
                novel_purchases=method == "diverse",
                # The benchmark predates near-tie retests.
                near_ties=False,
            )
        print(board, seed, method, result["challenger"], flush=True)
    return compare(args)


def compare(args):
    board, seed = args
    path = f"boards/{board}.txt"
    folder = ROOT / board / str(seed)
    records = {}
    players = {}
    prefix = None
    for method in METHODS:
        out = folder / method
        result = json.loads((out / "result.json").read_text())
        if prefix is None:
            prefix = result["stages"][:3]
        if result["stages"][:3] != prefix or result["search_games"] != 1000:
            raise ValueError("Unmatched searches")
        records[method] = {
            k: result[k] for k in ("challenger", "promoted", "validation", "refinement")
        }
        records[method]["trials"] = [
            dict(
                child=m["left"],
                parent=m["right"],
                games=m["games"],
                win_share=m["win_share"],
            )
            for stage in result["stages"]
            if stage["stage"] == "Explore"
            for m in stage["matches"]
        ]
        players[method] = runpy.run_path(str(out / "strategy.py"))[
            "create_recommendation"
        ]()
    matches = {}
    with StrategyBattle(
        board_config=load_board(path), workers=1, log_frequency=0
    ) as battle:
        signatures = {
            name: genome_signature(player) for name, player in players.items()
        }
        results = {}
        for old, new in combinations(METHODS, 2):
            key = f"{new}_vs_{old}"
            matchup = signatures[new], signatures[old]
            if matchup in results:
                matches[key] = results[matchup]
                continue
            if signatures[new] == signatures[old]:
                matches[key] = dict(status="identical", win_share=0.5, games=0)
                continue
            (match,) = play_matches(
                battle,
                [(players[new], players[old])],
                first_seed=run_seed_base(seed) + 7_300_000,
                pairs=200,
            )
            if match.capped:
                raise RuntimeError("Incomplete comparison")
            matches[key] = results[matchup] = verdict(match)
    row = dict(board=board, seed=seed, methods=records, matches=matches)
    (folder / "row.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()
    os.environ["PY_OVERLORD_RECORD"] = "0"
    tasks = [(board, seed) for seed in (731, 732) for board in BOARDS]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(case, tasks))
    Path("scripts/data/refinement_benchmark.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )
