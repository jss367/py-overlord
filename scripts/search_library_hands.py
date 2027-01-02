"""Compare hand play with the Gold-supported Library purchase order fixed."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import random
from statistics import stdev

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from scripts.search_library_bridge import LibraryBridge, PATROL
from scripts.search_patrol_mill import CARDS, Plan

BASE = (0, 0, 0, 0)
ORDER = "UMsRggBHBHRBHBHB"


def money(p):
    return p.coins + sum(c.stats.coins for c in p.hand if c.is_treasure)


class HandPlayer(LibraryBridge):
    """Each zero keeps that part of the original policy.

    Discard 1 spends spare Actions, 2 also allows Silver before a refill,
    3 protects a Bridge worth a Province. Sequence 1 plays Bridge first
    with a spare Action or a guaranteed Province, 2 favors small refills.
    Filter 1 limits terminals to available Actions. Thin 1 protects cash
    thresholds, 2 also stops upgrading late. Town 1 saves the last village
    for its draw when enough Actions remain to clear the Bridges first.
    """

    def __init__(self, settings):
        super().__init__(ORDER, 0, 4, 1)
        self.discard, self.sequence, self.filter_draw, self.thin, *extra = settings
        self.town = bool(extra and extra[0])

    def choose_action(self, state, choices):
        p = state.current_player
        pick = self.action(state, p, choices)
        if pick and pick.name == "Library":
            self.stats["library"] += 1
            # Library itself is still in hand at selection time.
            self.stats["small"] += len(p.hand) <= 3
        if (
            pick
            and pick.name == "Shanty Town"
            and sum(c.is_action for c in p.hand) == 1
        ):
            self.stats["town_draw"] += 1
        return pick

    def action(self, state, p, choices):
        if not self.sequence and not self.thin and not self.town:
            return super().choose_action(state, choices)
        h = Counter(c.name for c in p.hand)
        available = {c.name: c for c in choices if c}
        late = self.thin == 2 and state.supply["Province"] <= 4
        if h["Upgrade"] and not p.cost_reduction and not late:
            copper = h["Copper"] and (
                not self.thin or h["Library"] or money(p) not in (5, 6, 8)
            )
            if h["Estate"] or copper:
                return available["Upgrade"]
        if h["Mill"]:
            return available["Mill"]
        # Leave Shanty Town as the last Action card for its two-card draw.
        if (
            self.town
            and h["Shanty Town"] == 1
            and 0 < h["Bridge"] < p.actions
            and not h["Library"]
            and not h["Upgrade"]
        ):
            return available["Bridge"]
        if h["Shanty Town"]:
            return available["Shanty Town"]
        if h["Library"] and h["Bridge"]:
            if not self.sequence:
                return super().choose_action(
                    state, [available["Bridge"], available["Library"]]
                )
            if p.actions > 1:
                return available["Bridge"]
            # Bridge is worth two toward a single Province. Allow a refill
            # instead when the alternative policy has a small hand.
            if money(p) + p.cost_reduction >= 6 and (
                self.sequence == 1 or len(p.hand) >= 6
            ):
                return available["Bridge"]
            return available["Library"]
        return available.get("Library") or available.get("Bridge")

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        if not self.discard:
            return super().choose_cards_to_discard(
                state, player, choices, count, reason=reason
            )
        h = Counter(c.name for c in choices)
        refill = h["Library"] > 0
        slots = player.actions + h["Shanty Town"]
        spare = max(0, h["Bridge"] + int(refill) - slots)
        candidates = []
        kept_library = False
        for c in choices:
            if c.name == "Library" and not kept_library:
                kept_library = True
                continue
            if c.name == "Bridge":
                if not spare:
                    continue
                spare -= 1
            if c.name in ("Mill", "Shanty Town", "Gold"):
                continue
            rank = {"Copper": 1, "Silver": 2}.get(c.name, 0)
            if rank == 2 and not (self.discard == 2 and refill):
                continue
            candidates.append((rank, c))
        candidates.sort(key=lambda pair: pair[0])
        if len(candidates) < 2 or (not refill and candidates[0][0]):
            return []
        picks = [c for _, c in candidates[:2]]
        if (
            self.discard == 3
            and refill
            and any(c.name == "Bridge" for c in picks)
            and money(player) + player.cost_reduction >= 6
        ):
            # Preserve the Bridge if it already guarantees a Province.
            return super().choose_cards_to_discard(
                state, player, choices, count, reason=reason
            )
        if any(c.is_action for c in picks):
            self.stats["action_discards"] += 1
        return picks

    def should_keep_library_action(self, state, player, card):
        if not self.filter_draw:
            return super().should_keep_library_action(state, player, card)
        if not player.actions:
            return False
        h = Counter(c.name for c in player.hand)
        if card.name == "Bridge":
            return h["Bridge"] < player.actions + h["Shanty Town"]
        if card.name == "Library":
            return (
                not h["Library"]
                and bool(h["Mill"])
                and player.actions + h["Shanty Town"] > h["Bridge"]
            )
        if card.name == "Upgrade":
            return False
        return True


def play(task):
    spec, seed, n = task
    total = Counter()
    scores = []
    for i in range(n):
        random.seed(seed + i // 2)
        engine = HandPlayer(spec)
        ais = [engine, Plan(PATROL)]
        game = GameState(players=[], supply={})
        game.log_callback = lambda *_: None
        game.initialize_game(ais[::-1] if i % 2 else ais, [get_card(c) for c in CARDS])
        double = False
        while not game.is_game_over():
            track = game.phase == "buy" and game.current_player.ai is engine
            left = game.supply["Province"]
            game.play_turn()
            if track and left - game.supply["Province"] >= 2:
                double = True
        assert game._normal_game_end_reached()
        a, b = game.players[::-1] if i % 2 else game.players
        x, y = [(p.get_victory_points(), -p.turns_taken) for p in (a, b)]
        total.update(engine.stats)
        total["wins"] += x > y
        total["ties"] += x == y
        total["double"] += double
        scores.append((x > y) + 0.5 * (x == y))
    return spec, total, scores


def run(plans, *, seed, n):
    totals = {p: Counter() for p in plans}
    outcomes = {p: [] for p in plans}
    with ProcessPoolExecutor(12) as pool:
        for spec, s, scores in pool.map(
            play,
            [
                (p, seed + i // 2, min(n - i, 40))
                for p in plans
                for i in range(0, n, 40)
            ],
        ):
            totals[spec].update(s)
            outcomes[spec].extend(scores)
    for spec, s in sorted(totals.items(), key=lambda pair: -sum(outcomes[pair[0]])):
        print(spec, dict(s))
        if BASE in plans and spec != BASE:
            differences = [a - b for a, b in zip(outcomes[spec], outcomes[BASE])]
            pairs = [(a + b) / 2 for a, b in zip(differences[::2], differences[1::2])]
            print(
                "Change vs original, percentage points and approximate 95% margin",
                100 * sum(differences) / n,
                196 * stdev(pairs) / len(pairs) ** 0.5,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("screen", "refine", "validate"))
    stage = parser.parse_args().stage
    if stage == "screen":
        run(list(product(range(3), range(3), range(2), range(2))), seed=900000, n=320)

    elif stage == "refine":
        run(
            [
                BASE,
                (0, 0, 0, 0, 1),
                (1, 0, 0, 0, 1),
                (3, 0, 0, 0, 1),
                (3, 1, 1, 0, 1),
                (3, 1, 1, 2, 1),
                (3, 0, 1, 2, 1),
                (0, 0, 0, 2, 1),
                (2, 1, 1, 0, 1),
            ],
            seed=920000,
            n=600,
        )
    elif stage == "validate":
        run([BASE, (0, 0, 0, 0, 1), (2, 1, 1, 0, 1)], seed=940000, n=3200)
