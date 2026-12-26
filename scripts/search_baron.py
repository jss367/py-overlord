"""Paired-seat search on Baron and Crossroads. Run from the repository root."""

from concurrent.futures import ProcessPoolExecutor
from functools import partial
import argparse
import json
import multiprocessing
import random
import statistics

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.strategy.strategies.baron_crossroads import BaronCrossroads

BOARD = load_board("boards/baron_crossroads.txt")
# Tokens are ordered by priority. A number caps total ownership.
NAMES = {
    "B": "Baron",
    "X": "Crossroads",
    "l": "Laboratory",
    "v": "Village",
    "s": "Smithy",
    "M": "Moat",
    "g": "Gardens",
    "b": "Bureaucrat",
    "d": "Distant Lands",
    "a": "Vassal",
    "m": "Merchant",
    "c": "Chancellor",
    "h": "Counting House",
    "G": "Gold",
    "S": "Silver",
    "C": "Copper",
}


def make(spec):
    """Read purchase priorities followed by optional Duchy, Estate and wait-for-Estate settings."""
    order, *params = spec.split("/")
    rules = [(NAMES[token[0]], int(token[1:] or 99)) for token in order.split()]
    return BaronCrossroads(rules, *map(int, params))


def play(task):
    a, b, seed, pairs, kingdom = task
    scores = []
    counts = [0, 0, 0]
    for i in range(pairs):
        points = 0
        for seat in (0, 1):
            random.seed(seed + i)
            ais = [GeneticAI(make(a)), GeneticAI(make(b))]
            state = GameState(players=[], supply={})

            extra = False

            def observe(event):
                nonlocal extra
                if (
                    event[0] == "action"
                    and event[1] == ais[0].name
                    and event[2].startswith("buys ")
                    and state.current_player.bought_this_turn
                ):
                    extra = True

            state.log_callback = observe
            state.initialize_game(
                ais[::-1] if seat else ais, [get_card(n) for n in kingdom]
            )
            while not state.is_game_over():
                state.play_turn()
            if not state.is_game_over(ignore_turn_limit=True):
                raise RuntimeError("Game reached the simulator turn limit")
            counts[2] += extra
            p, q = state.players[seat], state.players[1 - seat]
            for j, player in enumerate((p, q)):
                counts[j] += player.count_in_deck("Baron") > 0
            x, y = [
                (player.get_victory_points(), -player.turns_taken) for player in (p, q)
            ]
            points += 1 if x > y else 0.5 if x == y else 0
        scores.append(points / 2)
    return scores, counts


def evaluate(pool, plans, rivals, seed, pairs, *, published=True):
    kingdom = (
        BOARD.kingdom_cards
        if published
        else [
            {
                "Distant Lands": "Bureaucrat",
                "Vassal": "Chancellor",
                "Merchant": "Counting House",
            }.get(n, n)
            for n in BOARD.kingdom_cards
        ]
    )
    unknown = (
        {name for spec in plans + rivals for name, _ in make(spec).params["order"]}
        - set(kingdom)
        - {"Silver", "Gold", "Copper"}
    )
    if unknown:
        raise ValueError(f"Unavailable piles: {sorted(unknown)}")
    tasks = [
        (a, b, seed + i, min(25, pairs - i), kingdom)
        for a in plans
        for b in rivals
        if a != b
        for i in range(0, pairs, 25)
    ]
    data = {}
    for (a, b, _, _, _), (scores, counts) in zip(tasks, pool.map(play, tasks)):
        results, totals = data.setdefault((a, b), ([], [0, 0, 0]))
        results.extend(scores)
        for i in range(3):
            totals[i] += counts[i]
    ranking = {}
    for (a, b), (scores, counts) in data.items():
        rate = statistics.mean(scores)
        margin = 1.96 * statistics.stdev(scores) / len(scores) ** 0.5
        ranking.setdefault(a, []).append(rate)
        print(
            json.dumps(
                dict(
                    plan=a,
                    opponent=b,
                    games=2 * pairs,
                    seed=seed,
                    share=rate,
                    margin=margin,
                    baron_games=counts[:2],
                    multiple_buy_games=counts[2],
                )
            )
        )
    for a in set(plans).intersection(rivals):
        ranking[a].append(0.5)
    for a in sorted(ranking, key=lambda k: -statistics.mean(ranking[k])):
        print(f"{statistics.mean(ranking[a]):.4f} {a}")


BASE = [
    "G S",
    "G s2 S",
    "G l S",
    "G l s2 S X2",
    "G l s3 v3 S X2",
    "G h1 S",
    "G b1 S",
    "G c1 S",
    "G M2 S",
    "G l X2 S",
    "G l s2 X3 S",
    "G l b1 S X2",
    "l4 G S X2",
    "G s2 v2 S",
    "G l h1 S X2",
    "G l s2 S X4 g",
    "g X4 S C",
    "G l g S X3 C",
]
SCREEN = [prefix + plan for plan in BASE for prefix in ("", "B1 ", "B2 ")] + [
    f"G l B{i} {suffix}"
    for i in (1, 2, 3)
    for suffix in ("S", "S X2", "X3 S", "s2 S X3", "s3 v4 S X2", "g X3 S C")
]
RIVALS = ["G l s2 S X2", "B1 G l S X2", "G s2 S"]

REFINE = [
    " ".join(x for x in ("G l", baron, draw, "S X3") if x)
    for baron in ("", "B1", "B2", "B3", "B4")
    for draw in ("", "s1", "s2")
] + [
    "B2 l4 G S X2",
    "G l B3 S X2",
    "G l B2 S X2",
    "G l s2 S X2",
    "G l b1 S X2",
    "G l s2 S X4 g",
    "G l B2 S",
    "G l s1 S",
    "G l B2 X2 S",
    "G l B2 s2 S X3/4/2/1",
    "G l B3 S X2/4/2/1",
    "G l B2 S X3/5/3",
    "G l B3 S X3/5/3",
    "G l s2 S X3/5/3",
    "G l s2 S X3/3/1",
    "G l B3 S X3/3/1",
    "G l B2 S X3/3/1",
    "G l s1 X2 S",
]

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage",
        choices=(
            "screen",
            "refine",
            "validate",
            "combine",
            "challenge",
            "confirm",
            "final",
            "alternatives",
            "rematch",
        ),
    )
    parser.add_argument(
        "--include-retired",
        action="store_true",
        help="Allow historical first-edition experiments",
    )
    args = parser.parse_args()
    historical = args.stage not in {"final", "alternatives", "rematch"}
    if historical and not args.include_retired:
        parser.error("Historical stages require --include-retired")
    with ProcessPoolExecutor(
        12, mp_context=multiprocessing.get_context("fork")
    ) as pool:
        run = partial(evaluate, pool, published=not historical)
        if args.stage == "rematch":
            run(
                ["G l B2 S X3", "G l B3 S X3", "G d B2 S X2"],
                ["G d s1 S X2", "G l B2 S X3"],
                893000,
                500,
            )
        elif args.stage == "alternatives":
            run(
                ["G l B2 S X3"],
                [
                    "G d2 l S X2",
                    "G l3 d S X2",
                    "G l s1 d S X2",
                    "G l g S X3 C",
                    "G s2 S",
                    "G l M2 S X2",
                    "G l a1 S X2",
                    "G l m2 s1 S X2",
                    "G l B2 m2 S X3",
                    "G l s2 S X3/3/1",
                ],
                892000,
                250,
            )
        elif args.stage == "final":
            run(
                ["G l B2 S X3"],
                [
                    "G l S X3",
                    "G l s2 S X2",
                    "G l s1 S X3",
                    "G d l S X2",
                    "G d s1 S X2",
                    "G l B2 S",
                    "G l B1 S X3",
                    "G l B3 S X3",
                    "G l s3 v3 S X2",
                    "G l m2 S X2",
                ],
                890000,
                500,
            )
        elif args.stage == "confirm":
            run(["G l B2 S X3"], ["G l b2 S X2", "G l b1 s1 S X2"], 881000, 1200)
        elif args.stage == "challenge":
            run(
                ["G l B2 S X3", "G l b1 S X2"],
                [
                    "G l b2 S X2",
                    "G l b1 s1 S X2",
                    "G l b1 S X3",
                    "G l s2 S X2",
                    "G S",
                    "G l B2 s2 S X3",
                ],
                879000,
                250,
            )
        elif args.stage == "combine":
            run(
                ["G l b1 B2 S X2", "G l B2 b1 S X2"],
                ["G l b1 S X2", "G l B2 S X3"],
                877000,
                500,
            )
        elif args.stage == "validate":
            run(
                ["G l B2 S X3"],
                [
                    "G l S X3",
                    "G l b1 S X2",
                    "G l s2 S X2",
                    "G l B1 S X3",
                    "G l B3 S X3",
                    "G l B2 S",
                    "G l B3 s1 S X3",
                    "G l B2 S X2",
                ],
                875000,
                800,
            )
        elif args.stage == "screen":
            run(SCREEN, RIVALS, 871000, 30)
        elif args.stage == "refine":
            run(REFINE, ["G l B2 S X2", "G l s2 S X2"], 872000, 60)
