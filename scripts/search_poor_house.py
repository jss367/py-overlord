"""Paired-seat comparisons on the Poor House board with Shelters. Run from the repository root."""

from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
import argparse
import json
import multiprocessing
import os
from pathlib import Path
import random
import statistics

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.strategy.strategies.big_money import create_big_money_late_points
from dominion.strategy.strategies.poor_house_shelters import PoorHouseShelters

BOARD = load_board("boards/poor_house_shelters.txt")
OUTPUT = Path("scripts/data/poor_house_shelters_validation.json")
# Tokens are ordered by priority. A number caps total ownership.
NAMES = {
    "H": "Hunting Grounds",
    "A": "Altar",
    "C": "Count",
    "R": "Graverobber",
    "P": "Pillage",
    "D": "Death Cart",
    "F": "Forager",
    "T": "Storeroom",
    "Q": "Squire",
    "O": "Poor House",
    "G": "Gold",
    "S": "Silver",
}
SETTINGS = dict(
    green_turn=9,
    duchy=5,
    slack=3,
    copper_keep=0,
    copper_first=True,
    trash_squire=4,
    trash_necropolis=True,
    w_pillage=3.0,
    w_hunting=1.0,
)
ORDER = "F2 H6 O1 Q8 O7"


def spec(order=ORDER, **changes):
    return order + "|" + json.dumps(SETTINGS | changes, sort_keys=True)


BEST = spec()
MONEY = "H1 G P2 S"
ROBBER = "H2 G2 R3 G P1 S"

# Leading plans from the search and simple Treasure decks, then plans built on
# Kingdom cards that the leaders skip.
RIVALS = {
    "Pillage and Gold": MONEY,
    "Graverobber and Hunting Grounds": ROBBER,
    "Graverobber, three Hunting Grounds, one Count": "H3 R3 G2 C1 P1 S",
    "One Hunting Grounds and Gold (blind search 11)": "H1 G S",
    "Two Death Carts, two Pillages and Gold (blind search 12)": "G D2 P2 S",
    "Gold and Silver only": "G S",
    "Big Money Late Points": "big money",
    "Same engine, first Poor House after Squires": spec("F2 H6 Q8 O7"),
    "Count money": "H1 G C2 P2 S",
    "Storeroom money": "H1 G P2 S2 T1 S",
    "Altar money": "A1 H1 G P2 S",
    "Death Cart money": "H1 G D1 P2 S",
    "Altar in the engine": spec("F2 H2 A1 H6 O1 Q8 O7"),
}
# Each changes one part of the recommendation.
CHANGES = {
    "Skip Poor House": spec("F2 H6 Q8"),
    "Skip Poor House, buy Gold and Silver": spec("F2 H6 G Q8 S", copper_keep=7),
    "Skip Squire": spec("F2 H6 O7"),
    "Skip Hunting Grounds": spec("F2 O1 Q8 O7"),
    "Skip Forager": spec("H6 O1 Q8 O7"),
    "One Forager": spec("F1 H6 O1 Q8 O7"),
    "Three Foragers": spec("F3 H6 O1 Q8 O7"),
    "Keep Coppers": spec(copper_keep=7),
    "Never trash Squires for Pillage": spec(trash_squire=0),
    "Buy Provinces from the start": spec(green_turn=0),
    "Buy Provinces from turn 11": spec(green_turn=11),
    "Add one Graverobber": spec("F2 H6 O1 R1 Q8 O7"),
    "Add one Pillage": spec("F2 H6 O1 P1 Q8 O7"),
}

BENCHMARKS = [MONEY, ROBBER, spec("F2 H6 Q8 O7")]
REFINE = [
    "F2 H6 O1 Q8 O7", "F2 H6 O2 Q8 O7", "F2 H6 O3 Q8 O7", "F2 H4 O1 Q8 O7",
    "F2 H6 O1 Q6 O7", "F2 H6 O1 Q10 O10", "F2 H6 O1 Q1 O2 Q8 O7",
    "F2 H6 O1 Q4 O3 Q8 O7", "F2 S1 H6 O1 Q8 O7", "F2 H3 G1 H6 O1 Q8 O7",
]
SCREEN = [
    "G S", "H1 G S", "H3 G S", "H1 G P2 S", "H1 G P2 C1 S", "H1 G P2 R1 S",
    "H1 G P2 S2 T1 S", "H1 A1 G P2 S", "G D2 P2 S", "H1 G D2 S",
    "H3 R3 S", "H3 R2 P1 S", "H3 R3 G2 C1 P1 S", "H2 G2 R3 G P1 S",
    spec("F2 H6 Q8 O7"), spec("F2 H6 O1 Q8 O7"), spec("F2 H6 Q8 O7 R2"),
    spec("F2 H2 A1 H6 Q8 O7"), spec("F2 H6 C1 Q8 O7"),
]


def make(plan):
    if plan == "big money":
        return create_big_money_late_points()
    order, _, settings = plan.partition("|")
    rules = [(NAMES[token[0]], int(token[1:] or 99)) for token in order.split()]
    return PoorHouseShelters(rules, **json.loads(settings or "{}"))


def play(task):
    a, b, seed, pairs = task
    scores, turns, capped, ties = [], 0, 0, 0
    for i in range(pairs):
        points = 0
        for seat in (0, 1):
            random.seed(seed + i)
            ais = [GeneticAI(make(a)), GeneticAI(make(b))]
            state = GameState(players=[], supply={})
            state.log_callback = lambda *_: None
            state.initialize_game(
                ais[::-1] if seat else ais,
                [get_card(name) for name in BOARD.kingdom_cards],
                use_shelters=BOARD.shelters,
            )
            while not state.is_game_over():
                state.play_turn()
            turns += state.turn_number
            if not state.is_game_over(ignore_turn_limit=True):
                capped += 1  # An unfinished game counts as a tie.
                points += 0.5
                ties += 1
                continue
            x, y = [
                (p.get_victory_points(), -p.turns_taken)
                for p in (state.players[seat], state.players[1 - seat])
            ]
            points += 1 if x > y else 0.5 if x == y else 0
            ties += x == y
        scores.append(points / 2)
    return scores, turns, capped, ties


def evaluate(pool, matches, seed, pairs):
    """Yield one record per (plan, opponent)."""
    tasks = [
        (a, b, seed + i, min(10, pairs - i))
        for a, b in matches
        for i in range(0, pairs, 10)
    ]
    results = zip(tasks, pool.map(play, tasks))
    for (a, b), group in groupby(results, key=lambda item: item[0][:2]):
        batches = [result for _, result in group]
        scores = [score for batch in batches for score in batch[0]]
        ties = sum(batch[3] for batch in batches)
        yield dict(
            plan=a, opponent=b, games=2 * pairs, seed=seed,
            wins=round(2 * sum(scores) - ties / 2), ties=ties,
            share=round(statistics.mean(scores), 4),
            margin=round(1.96 * statistics.stdev(scores) / len(scores) ** 0.5, 4),
            turns=round(sum(batch[1] for batch in batches) / (2 * pairs), 1),
            capped=sum(batch[2] for batch in batches),
        )


def rank(pool, plans, rivals, seed, pairs):
    rows = list(evaluate(pool, [(a, b) for a in plans for b in rivals if a != b], seed, pairs))
    shares = {a: [r["share"] for r in rows if r["plan"] == a] for a in plans}
    for a in sorted(plans, key=lambda a: -statistics.mean(shares[a])):
        print(f"{statistics.mean(shares[a]):.3f}", shares[a], a)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("screen", "refine", "validate", "variants"))
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--pairs", type=int)
    args = parser.parse_args()
    context = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(args.workers, mp_context=context) as pool:
        if args.stage == "screen":
            rank(pool, SCREEN, BENCHMARKS, 991000, args.pairs or 50)
        elif args.stage == "refine":
            rank(pool, [spec(o) for o in REFINE], BENCHMARKS, 992000, args.pairs or 150)
        elif args.stage == "variants":
            plans = [BEST, spec(trash_squire=0), spec(green_turn=0)]
            rivals = [MONEY, ROBBER, "H1 G S", "H3 R3 G2 C1 P1 S", BEST]
            rank(pool, plans, rivals, 1010000, args.pairs or 500)
        else:
            pairs = args.pairs or 1000
            stages = [
                (BEST, RIVALS, pairs),
                (MONEY, {"Pillage and Gold against Graverobber": ROBBER}, pairs),
                (BEST, CHANGES, max(2, pairs // 2)),
            ]
            rows = []
            for plan, opponents, count in stages:
                names = {b: name for name, b in opponents.items()}
                matches = [(plan, b) for b in opponents.values()]
                for row in evaluate(pool, matches, 980000, count):
                    row["label"] = names[row["opponent"]]
                    rows.append(row)
                    print(f"{row['share']:.4f} ±{row['margin']:.4f} {row['turns']} "
                          f"capped={row['capped']} {row['label']}", flush=True)
            OUTPUT.write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
