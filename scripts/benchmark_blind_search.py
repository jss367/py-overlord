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
EVALUATORS = ("plans", "rivals")
GENERATORS = ("rivals", "expanded")
REFINEMENT = ("expanded", "adaptive")
# Chained draw builds on the current search, including adaptive refinement.
DRAW = ("adaptive", "draw")
SCORING = ("draw", "scoring")
DRAW_CASES = (("butcher_sentry", "Sentry Artisan"), *CASES)


def train(root, method, workers, seed, games, pairs, *, cases=CASES):
    for i, (board, _) in enumerate(cases):
        print(method, board, flush=True)
        record = run(
            f"boards/{board}.txt",
            root / method / board,
            blind=True,
            classic=method == "classic",
            money_shortlist=method == "plans",
            original_plans=method == "rivals",
            chained_draw=method in ("draw", "scoring"),
            scoring=method == "scoring",
            spare_buys=False,  # Keep the historical scoring comparison isolated.
            fixed_refinement=method == "expanded",
            seed=seed + i,
            search_games=games,
            validation_pairs=pairs,
            workers=workers,
        )
        if record["search_games"] != games:
            raise ValueError(f"Search spent {record['search_games']} of {games} games")


def evaluate(
    root, workers, seed, games, pairs, test_pairs, *, cases=CASES, methods=METHODS
):
    """Compare saved recommendations on fresh shuffles, including any fallback."""
    # Require every round before the experimental change to be identical.
    shared_rounds = {GENERATORS: 1, EVALUATORS: 2, REFINEMENT: 3, DRAW: 1, SCORING: 3}.get(
        methods, 0
    )
    earlier, later = methods
    rows = []
    for i, (board, name) in enumerate(cases):
        players = []
        path = f"boards/{board}.txt"
        row = dict(board=board, expert=name, seed=seed + i)
        stages = None
        originals = None
        for method in methods:
            folder = root / method / board
            record = json.loads((folder / "result.json").read_text())
            if not (
                record["blind"]
                and record["classic"] == (method == "classic")
                and bool(record.get("playoff"))
                == (method in ("rivals", "expanded", "adaptive", "draw", "scoring"))
                and record.get("expanded", False)
                == (method in ("expanded", "adaptive", "draw", "scoring"))
                and record.get("adaptive", False) == (method in ("adaptive", "draw", "scoring"))
                and record.get("chained_draw", False) == (method in ("draw", "scoring"))
                and record.get("scoring", False) == (method == "scoring")
                and record["board"] == path
                and record["seed"] == seed + i
                and record["validation_pairs"] == pairs
                and record["search_games"] == games
            ):
                raise ValueError(f"Unexpected search record for {folder}")
            if shared_rounds:
                prefix = record["stages"][:shared_rounds]
                if stages is not None and stages != prefix:
                    raise ValueError(f"Different opening rounds for {board}")
                stages = prefix
            if methods in (GENERATORS, DRAW):
                labels = [m["left"] for m in record["stages"][1]["matches"]]
                if originals is not None:
                    if labels[: len(originals)] != originals:
                        raise ValueError(f"Missing original refinements for {board}")
                    row["added_candidates"] = len(labels) - len(originals)
                originals = labels
            if methods == REFINEMENT:
                final = next(s for s in record["stages"] if s["stage"] == "Final")
                labels = [m["left"] for m in final["matches"]]
                if originals is not None:
                    extra = (record.get("refinement") or {}).get("advanced")
                    if labels != originals + ([extra] if extra else []):
                        raise ValueError(f"Different original finalists for {board}")
                originals = labels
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
            if method in ("adaptive", "scoring"):
                row["refinement"] = record["refinement"]
                row["trials"] = [
                    s for s in record["stages"] if s["stage"] in ("Explore", "Develop")
                ]
        first_seed = run_seed_base(seed + i) + 7_000_000
        with StrategyBattle(
            board_config=load_board(path), workers=workers, log_frequency=0
        ) as battle:
            expert = battle.strategy_loader.get_strategy(name)
            if expert is None:
                raise ValueError(f"Unknown expert {name}")
            matchups = [(p, expert) for p in players]
            if shared_rounds:
                matchups.append((players[1], players[0]))
            old, new, *direct = play_matches(
                battle,
                matchups,
                first_seed=first_seed,
                pairs=test_pairs,
            )
        if any(result.capped for result in (old, new, *direct)):
            raise ValueError(f"Incomplete expert comparison for {board}")
        row[f"{earlier}_vs_expert"] = verdict(old)
        row[f"{later}_vs_expert"] = verdict(new)
        if shared_rounds:
            row[f"{later}_vs_{earlier}"] = verdict(direct[0])
        row.update(
            first_seed=first_seed,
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
    parser.add_argument("--output-dir", type=Path)
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument(
        "--compare-evaluators",
        action="store_true",
        help="Hold deck generation fixed and compare the money shortlist with early rival matches",
    )
    comparison.add_argument(
        "--compare-generators",
        action="store_true",
        help="Keep rival evaluation fixed and add engine plans during refinement",
    )
    comparison.add_argument(
        "--compare-scoring",
        action="store_true",
        help="Compare identical opening rounds with and without scoring plans in refinement",
    )
    comparison.add_argument(
        "--compare-draw",
        action="store_true",
        help="Compare expanded engine search with and without chaining draw and helpers",
    )
    comparison.add_argument(
        "--compare-refinement",
        action="store_true",
        help="Keep initial candidates and rival games fixed and compare adaptive refinement",
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=501)
    parser.add_argument("--games", type=int, default=3000)
    parser.add_argument("--validation-pairs", type=int, default=200)
    parser.add_argument("--test-pairs", type=int, default=500)
    parser.add_argument(
        "--board",
        action="append",
        choices=[board for board, _ in DRAW_CASES],
        help="Limit to one or more benchmark boards, in suite order",
    )
    args = parser.parse_args()
    suite = DRAW_CASES if args.compare_draw or args.compare_scoring or args.board else CASES
    cases = [case for case in suite if not args.board or case[0] in args.board]
    if not 100 <= args.test_pairs <= 1_000_000 or args.validation_pairs < 100:
        parser.error(
            "Use at least 100 pairs for validation and 100 to 1,000,000 for testing"
        )
    settings = (args.workers, args.seed, args.games, args.validation_pairs)
    methods, directory = METHODS, "blind"
    if args.compare_evaluators:
        methods, directory = EVALUATORS, "evaluators"
    if args.compare_generators:
        methods, directory = GENERATORS, "generators"
    if args.compare_scoring:
        methods, directory = SCORING, "scoring"
    if args.compare_draw:
        methods, directory = DRAW, "draw"
    if args.compare_refinement:
        methods, directory = REFINEMENT, "refinement"
    root = args.output_dir or Path("reports/search") / directory
    for method in methods:
        train(root, method, *settings, cases=cases)
    evaluate(root, *settings, args.test_pairs, cases=cases, methods=methods)


if __name__ == "__main__":
    main()
