"""Fork real $7 decisions in Double Plaza games and change just the Action pair."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import random
from statistics import fmean

from dominion.game.outcome import GameOutcome
from dominion.strategy.strategies.riverboat_panic import (
    create_soothsayer_ronin_double_plaza,
)
from scripts.compare_riverboat_decisions import DoublePlaza, MASON
from scripts.search_riverboat_panic import BROKER, BUTCHER, RONIN, SOOTH, deal


class Pair(DoublePlaza):
    def __init__(self, strategy, cards):
        super().__init__(strategy)
        self.cards = cards

    def choose_free_gain(self, state, player, choices, context):
        if context.source == MASON and context.sacrificed is None:
            name = self.cards[context.gain_number - 1]
            return next(c for c in choices if c.name == name)
        return super().choose_free_gain(state, player, choices, context)


def try_pair(state, cards):
    """Resume the original strategies immediately after the alternate purchase."""
    rng = random.getstate()
    try:
        branch = deepcopy(state)
        actor = branch.current_player
        original = actor.ai
        before = len(actor.gained_cards_this_turn)
        actor.ai = Pair(original.strategy, cards)
        branch.play_turn()
        actor.ai = original
        if not actor.bought_this_turn:  # the simulator vetoed a losing pileout
            return None
        assert actor.gained_cards_this_turn[before:] == [MASON, *cards]
        while not branch.is_game_over():
            branch.play_turn()
        return GameOutcome.from_state(branch)
    finally:
        random.setstate(rng)


def seven(seed, *, early_only=False):
    plan = create_soothsayer_ronin_double_plaza()
    state, _ = deal((plan, plan), seed, 0)
    forks = []
    capped = 0
    while not state.is_game_over():
        p = state.current_player
        if (
            state.phase != "buy"
            or not p.buys
            or p.coins + p.coin_tokens - p.debt != 7
            or not all(state.supply[n] for n in (MASON, SOOTH, RONIN))
        ):
            state.play_turn()
            continue
        seat = state.current_player_index
        sooth, ronin = p.count(SOOTH), p.count(RONIN)
        build = state.supply["Province"] > 4
        if early_only and (not build or ronin):
            state.play_turn()
            continue
        owned = {
            (False, False): "Neither",
            (False, True): RONIN,
            (True, False): SOOTH,
            (True, True): "Both",
        }
        label = owned[bool(sooth), bool(ronin)] if build else "Scoring"
        mason = bool(p.count(MASON))
        outcomes = {"Pair": try_pair(state, (SOOTH, RONIN))}
        if not early_only and build and sooth and not ronin:
            for other in (BUTCHER, BROKER):
                if state.supply[other]:
                    outcomes[other] = try_pair(state, (RONIN, other))
        state.play_turn()
        buy = next(iter(p.bought_this_turn), "Pass")
        if outcomes["Pair"] is not None:
            forks.append((seat, label, mason, buy, outcomes))
        capped += sum(o.truncated for o in outcomes.values() if o is not None)
    base = GameOutcome.from_state(state)
    rows = defaultdict(list)
    for seat, label, mason, buy, outcomes in forks:
        score = outcomes["Pair"].win_share(seat)
        delta = score - base.win_share(seat)
        rows[label].append(delta)
        rows[f"{label} vs {buy}"].append(delta)
        if label == "Both":
            rows[f"Both, Mason {mason}"].append(delta)
        for key in (BUTCHER, BROKER):
            if outcomes.get(key) is not None:
                rows[f"Pair vs Ronin + {key}"].append(
                    score - outcomes[key].win_share(seat)
                )
    return rows, capped + int(base.truncated)


def early_seven(seed):
    """Repeat only the before-Ronin comparisons on separate deals."""
    return seven(seed, early_only=True)


def summarize(pool, simulate, first, games):
    from dominion.analysis.seed_stats import t_interval

    samples = defaultdict(list)
    truncated = 0
    for rows, caps in pool.map(simulate, range(first, first + games), chunksize=8):
        truncated += caps
        for name, deltas in rows.items():
            samples[name].append((len(deltas), fmean(deltas)))
    results = {}
    for name, group in sorted(samples.items()):
        counts, values = zip(*group)
        results[name] = dict(
            positions=sum(counts),
            seeds=len(group),
            delta=fmean(values),
            interval=t_interval(values),
        )
        print(
            name,
            sum(counts),
            len(group),
            *(round(v * 100, 2) for v in (fmean(values), *t_interval(values))),
            flush=True,
        )
    return dict(first_seed=first, games=games, truncated=truncated, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--games", type=int, default=7000)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--early", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        if args.early:
            data = summarize(pool, early_seven, 500000, args.games)
        else:
            data = summarize(pool, seven, 400000, args.games)
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
