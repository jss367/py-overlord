"""Choose both players from board files alone, then unseal the expert opponents."""

import argparse
import json
from pathlib import Path
import runpy

from dominion.analysis.challenge_matches import play_matches, verdict, compare_control
from dominion.boards.loader import load_board
from dominion.search import run, run_seed_base
from dominion.simulation.strategy_battle import StrategyBattle

# The search receives only the board and seed. Do not substitute a better run
# after looking at an expert match.
CASES = (
    ("suzhou", "Suzhou Groundskeeper Engine"),
    ("calibration/first_game", "First Game Militia Market"),
    ("calibration/gardens_workshop", "Workshop First Gardens"),
    ("calibration/chapel_witch", "Chapel Witch Classic"),
    ("minion_courtier", "Minion Courtier Best Found"),
    ("stables_highway", "Stables Highway Best Found"),
    ("groundskeeper_margrave", "Margrave Library Monument Engine"),
    ("old_witch_rabble", "Old Witch Rabble Best Found"),
    ("sentry_hunting_party", "Sentry Hunting Party Best Found"),
    ("oslo", "Oslo Workers Village Magnate Multi Colony Engine"),
)
METHODS = ("classic", "plans")


def train(root, method, workers, seed, games, pairs, *, cases=CASES):
    for i, (board, _) in enumerate(cases):
        print(method, board, flush=True)
        record = run(
            f"boards/{board}.txt",
            root / method / board,
            blind=True,
            classic=method == "classic",
            seed=seed + i,
            search_games=games,
            validation_pairs=pairs,
            workers=workers,
        )
        if record["search_games"] != games:
            raise ValueError(f"Search spent {record['search_games']} of {games} games")


def evaluate(root, workers, seed, games, pairs, test_pairs, *, cases=CASES):
    rows = []
    for i, (board, name) in enumerate(cases):
        players = []
        path = f"boards/{board}.txt"
        row = dict(board=board, expert=name, seed=seed + i)
        for method in METHODS:
            folder = root / method / board
            record = json.loads((folder / "result.json").read_text())
            if not (
                record["blind"]
                and record["classic"] == (method == "classic")
                and record["board"] == path
                and record["seed"] == seed + i
                and record["validation_pairs"] == pairs
                and record["search_games"] == games
            ):
                raise ValueError(f"Unexpected search record for {folder}")
            player = runpy.run_path(str(folder / "strategy.py"))[
                "create_recommendation"
            ]()
            players.append(player)
            row[method] = dict(
                label=record["challenger"],
                family=record["family"],
                recommended=record["recommended"],
                promoted=record["promoted"],
                money_check=record["validation"],
            )
        first_seed = run_seed_base(seed + i) + 7_000_000
        with StrategyBattle(
            board_config=load_board(path), workers=workers, log_frequency=0
        ) as battle:
            expert = battle.strategy_loader.get_strategy(name)
            if expert is None:
                raise ValueError(f"Unknown expert {name}")
            old, new = play_matches(
                battle,
                [(p, expert) for p in players],
                first_seed=first_seed,
                pairs=test_pairs,
            )
        if old.capped or new.capped:
            raise ValueError(f"Incomplete expert comparison for {board}")
        row.update(
            first_seed=first_seed,
            classic_vs_expert=verdict(old),
            plans_vs_expert=verdict(new),
            change=new.share - old.share,
            change_interval=compare_control(old, new)["difference_interval"],
        )
        print(board, old.share, new.share, flush=True)
        rows.append(row)
    summary = dict(
        search_games_per_run=games,
        validation_pairs=pairs,
        expert_pairs=test_pairs,
        results=rows,
    )
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/search/blind"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=501)
    parser.add_argument("--games", type=int, default=3000)
    parser.add_argument("--validation-pairs", type=int, default=200)
    parser.add_argument("--test-pairs", type=int, default=500)
    parser.add_argument(
        "--board",
        action="append",
        choices=[board for board, _ in CASES],
        help="Limit to one or more benchmark boards, in suite order",
    )
    args = parser.parse_args()
    cases = [case for case in CASES if not args.board or case[0] in args.board]
    if not 100 <= args.test_pairs <= 1_000_000 or args.validation_pairs < 100:
        parser.error(
            "Use at least 100 pairs for validation and 100 to 1,000,000 for testing"
        )
    settings = (args.workers, args.seed, args.games, args.validation_pairs)
    for method in METHODS:
        train(args.output_dir, method, *settings, cases=cases)
    evaluate(args.output_dir, *settings, args.test_pairs, cases=cases)


if __name__ == "__main__":
    main()
