"""Replay exact $6 buys on the Riverboat board against the same continuation."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import random
from statistics import fmean

from dominion.ai.genetic_ai import GeneticAI
from dominion.game.outcome import GameOutcome
from dominion.strategy.strategies.riverboat_panic import create_soothsayer_ronin
from scripts.search_riverboat_panic import PLAZA, SOOTH, deal

PLAN = create_soothsayer_ronin().strategy_parameters()
MASON = "Stonemason"


class DoublePlaza(GeneticAI):
    def choose_buy(self, state, choices):
        return next((c for c in choices if c and c.name == MASON), None)

    def choose_free_gain(self, state, player, choices, context):
        if context.source == MASON and context.sacrificed is None:
            return next(c for c in choices if c.name == PLAZA)
        return super().choose_free_gain(state, player, choices, context)


def alternative(state):
    """Change just the buy phase. The engine handles overpay, Coffers and pileouts."""
    rng = random.getstate()
    try:
        branch = deepcopy(state)
        actor = branch.current_player
        original = actor.ai
        before = len(actor.gained_cards_this_turn)
        actor.ai = DoublePlaza(original.strategy)
        branch.play_turn()
        actor.ai = original
        if not actor.bought_this_turn:  # engine vetoed a losing pileout
            return None
        assert actor.gained_cards_this_turn[before:] == [MASON, PLAZA, PLAZA]
        split = False
        while not branch.is_game_over():
            if (
                branch.current_player is actor
                and branch.phase == "treasure"
                and any(c.name == MASON for c in actor.in_play)
                and actor.gained_cards_this_turn.count("Duchy") >= 2
            ):
                split = True
            branch.play_turn()
        return GameOutcome.from_state(branch), split
    finally:
        random.setstate(rng)


def replay(seed):
    state, _ = deal((PLAN, PLAN), seed, 0)
    forks = []
    while not state.is_game_over():
        p = state.current_player
        if (
            state.phase == "buy"
            and p.coins + p.coin_tokens - p.debt == 6
            and p.buys > 0
            and state.supply[PLAZA] >= 2
            and state.supply[MASON]
        ):
            seat = state.current_player_index
            attacks = p.count(SOOTH)
            other = alternative(state)
            state.play_turn()
            if other:
                buy = next(iter(p.bought_this_turn), "Pass")
                if buy == SOOTH:
                    buy = "Second Soothsayer" if attacks else "First Soothsayer"
                forks.append((seat, buy, *other))
        else:
            state.play_turn()
    original = GameOutcome.from_state(state)
    rows = defaultdict(list)
    for seat, buy, other, split in forks:
        delta = other.win_share(seat) - original.win_share(seat)
        for key in ("All", buy):
            rows[key].append((delta, split))
    return dict(rows), int(original.truncated) + sum(
        other.truncated for _, _, other, _ in forks
    )


def run(pool, first, games):
    from dominion.analysis.seed_stats import t_interval

    groups = defaultdict(list)
    caps = 0
    for result, truncated in pool.map(replay, range(first, first + games), chunksize=8):
        caps += truncated
        for key, pair in result.items():
            groups[key].append(pair)
    results = {}
    for key, group in sorted(groups.items()):
        # Each original game contributes once, even if both players faced this choice.
        values = [fmean(delta for delta, _ in rows) for rows in group]
        positions = sum(map(len, group))
        splits = sum(split for rows in group for _, split in rows)
        results[key] = dict(
            positions=positions,
            seeds=len(values),
            change=fmean(values),
            interval=t_interval(values),
            double_duchies=splits,
        )
        print(
            key,
            positions,
            len(values),
            *(
                round(100 * v, 2)
                for v in (fmean(values), *t_interval(values), splits / positions)
            ),
        )
    return dict(first_seed=first, games=games, truncated=caps, comparisons=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, default=300000)
    parser.add_argument("--games", type=int, default=5000)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        data = run(pool, args.first, args.games)
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
