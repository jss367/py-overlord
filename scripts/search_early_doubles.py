"""Optimize the first double Province against Patrol money."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import random

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from scripts.search_patrol_mill import CARDS, Plan
from scripts.search_library_bridge import LibraryBridge, PATROL


class Engine(LibraryBridge):
    """Mode 0 spends spare Actions on Bridge before refilling.

    Mode 1 refills a small hand first unless Bridge already secures two
    Provinces. Both skip redundant draw and trashing during the refill.
    """

    def choose_action(self, state, choices):
        p = state.current_player
        h = Counter(c.name for c in p.hand)
        available = {c.name: c for c in choices if c}
        names = ["Laboratory"]
        if not p.cost_reduction and h["Estate"] + h["Copper"]:
            names.append("Upgrade")
        names += ["Mill", "Shanty Town"]
        if h["Estate"] + h["Copper"] >= 2 and (p.actions > 1 or p.turns_taken <= 7):
            names.append("Trading Post")
        cash = p.coins + h["Copper"] + 2 * h["Silver"] + 3 * h["Gold"]
        bridges = min(p.actions, h["Bridge"])
        if bridges and cash + bridges >= 2 * (8 - p.cost_reduction - bridges):
            names.append("Bridge")
        if p.actions > 1 and (not self.mode or len(p.hand) >= 5):
            names.append("Bridge")
        names += ["Patrol", "Bridge", "Library"]
        if p.actions > 1 and len(p.hand) < 5 and self.mode:
            names.insert(names.index("Patrol"), "Library")
        return next((available[n] for n in names if n in available), None)

    def should_keep_library_action(self, state, player, card):
        if not player.actions:
            return False
        if card.name in ("Trading Post", "Upgrade", "Library"):
            return False
        return True


def play(task):
    spec, seed, n, full = task
    order, green, silver, mode = spec
    result = Counter()
    for i in range(n):
        random.seed(seed + i // 2)
        ai = (Engine if mode >= 0 else LibraryBridge)(order, green, silver, abs(mode))
        ais = [ai, Plan(PATROL)]
        game = GameState(players=[], supply={})
        game.log_callback = lambda *_: None
        game.initialize_game(ais[::-1] if i % 2 else ais, [get_card(c) for c in CARDS])
        first = 0
        two_bridges = False
        one_bridge = False
        best = 0
        while not game.is_game_over():
            p = game.current_player
            track = p.ai is ai and game.phase == "buy"
            left = game.supply["Province"]
            if full and track and p.turns_taken <= 12:
                # Measure buying power before any purchases at the table.
                one_bridge |= p.cost_reduction >= 1
                two_bridges |= p.cost_reduction >= 2
                if p.buys >= 2:
                    best = max(best, p.coins + 2 * p.cost_reduction)
            game.play_turn()
            if track:
                if not first and left - game.supply["Province"] >= 2:
                    first = p.turns_taken
                    result["any"] += 1
                    for t in (10, 12, 14):
                        if full or t <= 12:
                            result[t] += first <= t
                if not full and (first or p.turns_taken >= 12):
                    break
        if full:
            assert game._normal_game_end_reached()
            a, b = game.players[::-1] if i % 2 else game.players
            x, y = [(p.get_victory_points(), -p.turns_taken) for p in (a, b)]
            result["one_bridge"] += one_bridge
            result["two_bridges"] += two_bridges
            result["near"] += best >= 14
            result["wins"] += x > y
            result["ties"] += x == y
            result["five"] += all(
                any(c.name == name for c in a.all_cards())
                for name in ("Library", "Bridge", "Shanty Town", "Mill", "Upgrade")
            )
            result["early_wins"] += x > y and 0 < first <= 12
        result["games"] += 1
    return spec, result


def run(plans, n, seed, full=False):
    totals = {p: Counter() for p in plans}
    with ProcessPoolExecutor(12) as pool:
        for spec, s in pool.map(
            play,
            [
                (p, seed + i // 2, min(40, n - i), full)
                for p in totals
                for i in range(0, n, 40)
            ],
        ):
            totals[spec].update(s)
    for spec, s in sorted(totals.items(), key=lambda pair: -pair[1][12]):
        print(spec, dict(s))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("screen", "refine", "gold", "validate"))
    stage = parser.parse_args().stage
    if stage == "screen":
        opens = [
            "UMsR",
            "UsMR",
            "UBHRM",
            "UBsRM",
            "URBM",
            "UMBR",
            "UMBHR",
            "UsBRM",
            "UMsBR",
            "UMsTR",
            "TMUR",
            "TsURM",
            "TBR",
            "TsR",
            "UsR",
            "UBR",
            "UsP",
            "TsP",
            "UMLR",
            "UUsMR",
            "UMsRg",
            "UMsRB",
        ]
        tails = ["BHBHBHBHRB", "BBHHBHRBHB", "gBHBHBRBHB", "HBRBHBHBHB"]
        run(
            [(a + b, 13, s, m) for a, b, s, m in product(opens, tails, [0, 2], [0, 1])],
            40,
            710000,
        )
    elif stage == "refine":
        orders = [
            "UMsTRHBRBHBHBHB",
            "TBRgBHBHBRBHB",
            "UUsMRgBHBHBRBHB",
            "UMsRgBHBHBRBHB",
            "UMsRBHBHBHBHRB",
            "UMsRHBHMHRBHBHB",
            "UsMRgBHBHBHRB",
            "UMsRggBHBHRBHBHB",
            "UBsMRBBHHBHB",
            "UMsTRgBHBBHHB",
            "UMsTRBHBHBHBR",
            "TMsURBHBHBHB",
            "TMsRBHBHBHB",
            "TMsBRgBHBHBHB",
            "TsBRgBHBHBHB",
            "TsRgBHBHBHB",
            "TsRggBHBHBHB",
            "TsRBHBHBHB",
            "TsRBBHBHHB",
            "TsRHBHBBHB",
            "TsRBRBHHBHB",
            "TsBgRBHBHBHB",
            "TsPBgBHBHBHB",
            "TsPLBHBHBHB",
            "TsLBHBHLBHB",
            "TsURBHBHBHB",
            "TsUBRBHBHBHB",
            "TsTBRBHBHBHB",
            "TsTgRBBHHBHB",
            "TsTHRBBHBHB",
            "TsTHBBRBHBHB",
            "TsBgPBBHHBHB",
            "TsggBRBHBHB",
            "BsTRBHBHBHB",
            "BsRgBHBHBHB",
            "BsURBHBHBHB",
            "UMsTBRBHBHBHB",
            "UBsRMBHBHBHB",
            "UUsMRBHBHBHB",
            "UsTRBBHBHBH",
        ]
        run(
            [(a, 13, s, 0) for a in orders for s in ([0, 2] if "U" in a else [0])],
            240,
            720000,
        )
    elif stage == "gold":
        orders = [
            "UMsRggBHBHRBHBHB",
            "UMsRggBHBRB",
            "UMsRgggBHBHB",
            "UMsRgggBHHBB",
            "UMsRgggHBHBB",
            "UMsRgggBsHBHB",
            "UMsRgggsBHBHB",
            "UMsRggsgBHBHB",
            "UMsRggBBHHB",
            "UMsRggsHBHB",
            "UMsRgBgHBHB",
            "UMsRggRBHBHB",
            "UMsRggBHMHB",
            "UMsRgggBHBMH",
            "UMsRHBHMHRBHBHB",
            "UMsRggBHBBHH",
            "UMsRggBHBHLB",
            "UMsRggBHBPB",
            "UMsRggBHBTB",
            "UMsRgggBHBB",
        ]
        run(list(product(orders, [13], [1, 2, 3], [0])), 240, 730000)
    elif stage == "validate":
        # Negative mode selects the original Library player for comparison.
        run(
            [
                ("UMsRgggBHBMH", 13, 1, 0),
                ("UMsRgggBHBMH", 10, 1, 0),
                ("UMsRgggBHBMH", 0, 1, 0),
                ("UMsRggRBHBHB", 13, 1, 0),
                ("UMsRggBHBHRBHBHB", 0, 4, -1),
                ("UMsRHBHMHRBHBHB", 12, 2, -1),
                ("UMsRggBHBHRBHBHB", 12, 4, -1),
            ],
            2000,
            800000,
            True,
        )
