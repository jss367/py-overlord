"""Tune Mill, Shanty Town, Library, Upgrade and Bridge against Patrol money."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import random

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from scripts.search_patrol_mill import CARDS, Plan

PATROL = "PggPgM/0/4"


class LibraryBridge(Plan):
    """Use the Patrol search alphabet. H means Shanty Town and R means Library.

    Green is the earliest routine Province turn. Silver is the target for
    Estate conversions. Mode zero spends spare Actions on Bridge before
    refilling, while mode one prefers Library in a small hand.
    """

    def __init__(self, order, green, silver, mode):
        super().__init__(f"{order}/{green}/4")
        self.silver = silver
        self.mode = mode
        self.stats = Counter()
        self.finish_turn = None

    def choose_buy(self, state, choices):
        p = state.current_player
        left = state.supply["Province"]
        buy = {c.name: c for c in choices if c}
        counts = Counter(c.name for c in p.all_cards())
        double = p.buys >= 2 and p.coins >= 2 * max(0, 8 - p.cost_reduction)
        # Reevaluate after every purchase, but finish a multi-Province buy
        # even when only one more Province is affordable before the threshold.
        if double:
            self.finish_turn = p.turns_taken
        if "Province" in buy and (
            self.finish_turn == p.turns_taken
            or left <= 4
            or p.turns_taken >= self.green
        ):
            return buy["Province"]
        if left <= 4 and "Duchy" in buy:
            return buy["Duchy"]
        if left <= 2 and "Mill" in buy:
            return buy["Mill"]
        if left <= 1 and "Estate" in buy:
            return buy["Estate"]
        for name in self.order:
            if counts[name]:
                counts[name] -= 1
            elif name in buy:
                return buy[name]
        return buy.get("Province") or buy.get("Gold")

    def choose_action(self, state, choices):
        p = state.current_player
        cards = {c.name: c for c in choices if c}
        hand = Counter(c.name for c in p.hand)
        if (
            "Upgrade" in cards
            and (hand["Copper"] or hand["Estate"])
            and not p.cost_reduction
        ):
            return cards["Upgrade"]
        for name in ("Mill", "Shanty Town"):
            if name in cards:
                return cards[name]
        if "Bridge" in cards and "Library" in cards:
            cash = p.coins + hand["Copper"] + 2 * hand["Silver"] + 3 * hand["Gold"]
            if p.actions > 1 and (
                self.mode == 0 or len(p.hand) >= 6 or hand["Bridge"] > 1
            ):
                return cards["Bridge"]
            if p.actions == 1 and cash + 1 >= 8 - p.cost_reduction - 1:
                return cards["Bridge"]
        return cards.get("Library") or cards.get("Bridge")

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        refill = any(c.name == "Library" for c in choices)

        def rank(c):
            if c.is_victory and not c.is_action:
                return 0
            if c.name == "Copper":
                return 1
            if refill and c.name == "Upgrade":
                return 2
            if (
                refill
                and c.name == "Library"
                and sum(x.name == "Library" for x in choices) > 1
            ):
                return 3
            return 4

        picks = sorted(choices, key=rank)[:2]
        if len(picks) == 2 and rank(picks[1]) < 4 and (refill or rank(picks[0]) == 0):
            if all(c.name == "Library" for c in picks):
                return []
            if refill:
                self.stats["discard_with_library_in_hand"] += 1
            return picks
        return []

    def choose_card_to_gain_for_upgrade(self, state, player, exact_cost):
        if exact_cost == 3:
            n = sum(c.name == "Silver" for c in player.all_cards())
            if n < self.silver or not state.supply["Shanty Town"]:
                return get_card("Silver")
            return get_card("Shanty Town")
        return None

    def should_keep_library_action(self, state, player, card):
        if not player.actions:
            return False
        if card.name == "Upgrade":
            return not player.cost_reduction and any(
                c.name in ("Copper", "Estate") for c in player.hand
            )
        if card.name == "Library":
            return any(c.name == "Mill" for c in player.hand) and not any(
                c.name == "Library" for c in player.hand
            )
        return True


def match(task):
    plan, seed, n = task
    stats = Counter()
    for i in range(n):
        random.seed(seed + i // 2)
        engine = LibraryBridge(*plan)
        ais = [engine, Plan(PATROL)]
        state = GameState(players=[], supply={})
        state.log_callback = lambda *_: None
        state.initialize_game(ais[::-1] if i % 2 else ais, [get_card(c) for c in CARDS])
        bursts = 0
        first = False
        other_first = False
        while not state.is_game_over():
            buy_phase = state.phase == "buy"
            track = buy_phase and state.current_player.ai is engine
            before = state.supply["Province"]
            state.play_turn()
            if (
                buy_phase
                and not track
                and not other_first
                and before > state.supply["Province"]
            ):
                stats["other_first_turn"] += state.current_player.turns_taken
                stats["other_scored"] += 1
                other_first = True
            if track:
                gained = before - state.supply["Province"]
                stats[f"buy{gained}"] += 1
                if gained and not first:
                    first = True
                    stats["scored"] += 1
                    stats["first_turn"] += state.current_player.turns_taken
                bursts = max(bursts, gained)
        assert state._normal_game_end_reached()
        a, b = state.players[::-1] if i % 2 else state.players
        x, y = [(p.get_victory_points(), -p.turns_taken) for p in (a, b)]
        stats.update(engine.stats)
        stats.update(c.name for c in a.all_cards())
        stats["wins"] += x > y
        stats["ties"] += x == y
        stats["vp"] += x[0]
        stats["opponent"] += y[0]
        stats["multi"] += bursts >= 2
        stats["triple"] += bursts >= 3
        stats["games"] += 1
        stats["all_five"] += set(
            ["Upgrade", "Shanty Town", "Bridge", "Mill", "Library"]
        ) <= {c.name for c in a.all_cards()}
        stats["multi_wins"] += bursts >= 2 and x > y
        stats["thinned_copper"] += sum(c.name == "Copper" for c in a.all_cards()) < 7
    return plan, stats


def run(plans, seed, n):
    totals = {p: Counter() for p in plans}
    with ProcessPoolExecutor(12) as pool:
        for plan, stats in pool.map(
            match,
            [
                (p, seed + i // 2, min(40, n - i))
                for p in plans
                for i in range(0, n, 40)
            ],
        ):
            totals[plan].update(stats)
    for p, s in sorted(
        totals.items(), key=lambda item: -(item[1]["wins"] + item[1]["ties"] / 2)
    )[:10]:
        print(p, round((s["wins"] + s["ties"] / 2) / n, 4), dict(s))


ORDERS = [
    "sUMHRBHMHRBHBHB",
    "UMsRHBHMHRBHBHB",
    "URMHBHMHRBHBHB",
    "UHRMBHBHRMBHB",
    "UsBRHMHBHRMBHB",
    "sUMBHRHBMRHBHB",
    "sURMHBgHBRMHBHB",
    "sUMRHBHBRHMHB",
    "sMUHRBHBRHMHB",
    "sMURgHBRHBHMHB",
    "sMURHBHRMBHBHB",
    "sMUURHBHMBRHBHB",
    "UUMsRHBHMHRBHBHB",
    "sRUHMHBHRMBHB",
    "sUMRHMBHMBHRBHB",
]
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("screen", "refine", "validate"))
    stage = parser.parse_args().stage
    if stage == "screen":
        run(list(product(ORDERS, [0, 12], [0, 2], [0, 1])), 400000, 48)
    elif stage == "refine":
        orders = [
            "UMsRHBHMHRBHBHB",
            "UMsRBHBHRBHBHB",
            "UMsRgBHBHRBHBHB",
            "UMsRgRBHBHBHBHB",
            "UMsRBHBHBHBRHB",
            "UssMRBHBHBHRBH",
            "UMsRBBBHHRBHBH",
            "UMsRHBHBRBHBHB",
            "UMsRBHHBHRBHBHB",
            "UMsRBgBHHRBHBHB",
            "UMsRBHBHBHRBHB",
            "UMBHRBHBHRBHBH",
            "UMsRMBHBHBRBHBH",
            "UMsRHBMBHBHRBHB",
            "UMsRggBHBHRBHBHB",
            "UMsRsgBHBHRBHBHB",
            "UMsRsRBHBHBHBH",
            "UMsRssBHBHRBHBHB",
            "URMsBHBHBHRBHB",
            "UMsRUBHBHBHRBHB",
        ]
        run(list(product(orders, [0, 12], [2, 4], [1])), 500000, 80)
    elif stage == "validate":
        run(
            [
                ("UMsRggBHBHRBHBHB", 0, 4, 1),
                ("UMsRHBHMHRBHBHB", 0, 2, 1),
                ("UMsRHBHMHRBHBHB", 12, 2, 1),
                ("UMsRUBHBHBHRBHB", 15, 0, 0),
                ("UMsRggBHBHRBHBHB", 12, 4, 1),
            ],
            600000,
            1600,
        )
