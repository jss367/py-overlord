"""Reproduce the named-opponent benchmark, repeat searches and board-only runs."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import runpy

from scipy.stats import t

from dominion.analysis.challenge_matches import compare_control, play_matches, verdict
from dominion.boards.loader import load_board
from dominion.search import run
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.strategies.suzhou_groundskeeper import (
    create_suzhou_groundskeeper_engine,
)

# One search per primary board. The follow-ups never replace a primary result.
PRIMARY = (
    ("suzhou", "Suzhou Groundskeeper Engine", 41),
    ("calibration/chapel_witch", "Chapel Witch Classic", 42),
    ("minion_courtier", "Minion Courtier Best Found", 43),
    ("stables_highway", "Stables Highway Best Found", 44),
    ("calibration/wharf_bm", "Big Money Wharf", 45),
    ("calibration/first_game", "First Game Militia Market", 46),
    ("calibration/smithy_bm", "Double Smithy", 47),
    ("calibration/gardens_workshop", "Workshop First Gardens", 48),
)
REPEATS = tuple(("suzhou", PRIMARY[0][1], seed) for seed in (141, 241))
BOARD_ONLY = (("bazaar_council", None, 61), ("old_witch_rabble", None, 61))


def case_dir(root, case):
    board, _, seed = case
    return root / (Path(board).name + (f"-{seed}" if case in REPEATS else ""))


def components(root, workers):
    """Measure both changes to the first Suzhou challenger on a common new panel."""
    original = create_suzhou_groundskeeper_engine()
    module = runpy.run_path(str(case_dir(root, PRIMARY[0]) / "challenger.py"))
    winner = module["create_challenger"]()
    gains = deepcopy(original)
    gains.free_gain_priority = winner.free_gain_priority
    caps = deepcopy(winner)
    caps.free_gain_priority = original.free_gain_priority
    players = {"both": winner, "caps_only": caps, "gains_only": gains}
    seed = 3_600_000_000
    board = load_board("boards/suzhou.txt")
    with StrategyBattle(board_config=board, workers=workers, log_frequency=0) as battle:
        matches = play_matches(
            battle,
            [(player, original) for player in players.values()],
            first_seed=seed,
            pairs=500,
        )
    results = {
        name: verdict(match) for name, match in zip(players, matches, strict=True)
    }
    return dict(first_seed=seed, matches=results)


def other_opponents(root, workers):
    """Reproduce the diagnostic comparison that motivated the control check."""
    secondary = {
        "calibration/chapel_witch": "Double Witch",
        "calibration/gardens_workshop": "Gardens Workshop Rush",
    }
    panel = []
    for case in PRIMARY:
        board, name, seed = case
        path = case_dir(root, case)
        if (
            json.loads((path / "result.json").read_text())["validation"]["status"]
            != "improved"
        ):
            continue
        winner = runpy.run_path(str(path / "challenger.py"))["create_challenger"]()
        config = load_board(f"boards/{board}.txt")
        with StrategyBattle(
            board_config=config, workers=workers, log_frequency=0
        ) as battle:
            lookup = battle.strategy_loader.get_strategy
            opponents = ["Big Money Late Points"]
            if board in secondary:
                opponents.append(secondary[board])
            for i, opponent in enumerate(opponents):
                rival = lookup(opponent)
                first_seed = 3_700_000_000 + seed * 10_000 + i * 1000
                old, new = play_matches(
                    battle,
                    [(lookup(name), rival), (winner, rival)],
                    first_seed=first_seed,
                    pairs=500,
                )
                panel.append(
                    dict(
                        board=board,
                        opponent=opponent,
                        first_seed=first_seed,
                        **compare_control(old, new),
                    )
                )
    return panel


def summarize(root, component_results, panel):
    def read(case):
        record = json.loads((case_dir(root, case) / "result.json").read_text())
        record["stages"] = {
            stage["stage"]: sum(m["games"] for m in stage["matches"])
            for stage in record["stages"]
        }
        return record

    primary = [read(case) for case in PRIMARY]
    for row in primary:
        # Widen the individual t intervals for eight simultaneous comparisons.
        # Conservative for a clipped lower endpoint (never narrow a clipped CI).
        v = row["validation"]
        df = row["validation_pairs"] - 1
        factor = t.ppf(1 - 0.05 / (2 * len(PRIMARY)), df) / t.ppf(0.975, df)
        center = v["win_share"]
        half = max(center - v["interval"][0], v["interval"][1] - center) * factor
        v["simultaneous_interval"] = [max(0, center - half), min(1, center + half)]
    summary = dict(
        primary=primary,
        repeats=[read(case) for case in REPEATS],
        board_only=[read(case) for case in BOARD_ONLY],
        suzhou_components=component_results,
        other_opponents=panel,
    )
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("reports/search/benchmark")
    )
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    for case in PRIMARY + REPEATS + BOARD_ONLY:
        board, incumbent, seed = case
        run(
            f"boards/{board}.txt",
            case_dir(args.output_dir, case),
            incumbent=incumbent,
            classic=True,
            seed=seed,
            pairs=10,
            validation_pairs=1000,
            workers=args.workers,
        )
    summarize(
        args.output_dir,
        components(args.output_dir, args.workers),
        other_opponents(args.output_dir, args.workers),
    )


if __name__ == "__main__":
    main()
