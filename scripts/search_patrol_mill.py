"""Compare purchase sequences on the Patrol and Mill kingdom."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import random
import argparse

from dominion.ai.genetic_ai import GeneticAI
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.strategy.enhanced_strategy import EnhancedStrategy

CARDS = (
    "Patrol",
    "Laboratory",
    "Library",
    "Upgrade",
    "Courtier",
    "Trading Post",
    "Bridge",
    "Mill",
    "Shanty Town",
    "Pawn",
)
KEY = dict(zip("PLRUCTBMHWsg", (*CARDS, "Silver", "Gold")))


class Plan(GeneticAI):
    """Read the order left to right, skipping copies owned and unaffordable buys."""

    replayable = False  # Generic strategy serialization loses these AI overrides.

    def __init__(self, spec):
        super().__init__(EnhancedStrategy())
        order, green, duchy = spec.split("/")
        self.order = [KEY[k] for k in order]
        self.green = int(green)
        self.duchy = int(duchy)

    def choose_buy(self, state, choices):
        p = state.current_player
        left = state.supply["Province"]
        available = {c.name: c for c in choices if c}
        if left <= 4 or p.turns_taken >= self.green:
            if "Province" in available:
                return available["Province"]
        if left <= self.duchy and "Duchy" in available:
            return available["Duchy"]
        if left <= 2 and "Mill" in available:
            return available["Mill"]
        if left <= 1 and "Estate" in available:
            return available["Estate"]
        counts = Counter(c.name for c in p.all_cards())
        for name in self.order:
            if counts[name]:
                counts[name] -= 1
            elif name in available:
                return available[name]
        return available.get("Silver")

    def choose_action(self, state, choices):
        hand = Counter(c.name for c in state.current_player.hand)
        names = ["Laboratory", "Pawn"]
        if hand["Estate"] + hand["Copper"]:
            names.append("Upgrade")
        if hand["Courtier"] and hand["Mill"]:
            names.append("Courtier")
        names += ["Mill", "Shanty Town", "Patrol"]
        if hand["Estate"] + hand["Copper"] >= 2:
            names.append("Trading Post")
        names += ["Courtier", "Bridge", "Library"]
        available = {c.name: c for c in choices if c}
        return next((available[n] for n in names if n in available), None)

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        junk = [c for c in choices if c.is_victory and not c.is_action]
        if not junk and not any(c.name == "Library" for c in choices):
            return []
        return (junk + [c for c in choices if c.name == "Copper"])[:count]

    def choose_cards_to_trash(self, state, choices, count):
        return sorted(choices, key=lambda c: {"Estate": 0, "Copper": 1}.get(c.name, 2))[
            :count
        ]

    def choose_card_to_trash(self, state, choices):
        return self.choose_cards_to_trash(state, choices, 1)[0]

    def choose_card_to_gain_for_upgrade(self, state, player, exact_cost):
        if exact_cost == 3:
            return get_card(
                "Shanty Town"
                if "Shanty Town" in self.order and state.supply["Shanty Town"]
                else "Silver"
            )
        return None

    def should_keep_library_action(self, state, player, card):
        return player.actions > 0

    def choose_courtier_options(self, state, player, options, count):
        if (
            count == 2
            and not player.actions
            and any(c.name == "Mill" for c in player.hand)
        ):
            return ["coins", "action"]
        return ["coins", "gold"][:count]


def match(task):
    a, b, n, seed = task
    wins = ties = 0
    deck = Counter()
    for i in range(n):
        random.seed(seed + i // 2)
        ais = [Plan(a), Plan(b)]
        state = GameState(players=[], supply={})
        state.log_callback = lambda *_: None
        state.initialize_game(ais[::-1] if i % 2 else ais, [get_card(c) for c in CARDS])
        while not state.is_game_over() and state.turn_number < 160:
            state.play_turn()
        assert state._normal_game_end_reached()
        x, y = state.players[::-1] if i % 2 else state.players
        first, second = [(p.get_victory_points(), -p.turns_taken) for p in (x, y)]
        wins += first > second
        ties += first == second
        deck.update(c.name for c in x.all_cards())
    return a, b, wins, ties, {k: round(v / n, 1) for k, v in deck.items()}


BASE = [
    "gs",
    "sPggP",
    "PsPg",
    "sRgR",
    "sLggLL",
    "sTgP",
    "sUgLL",
    "sMCgC",
    "sMPgPM",
    "MPgPM",
    "sMMMPRg",
    "sUHPBHPLBHLB",
    "sTHPBHPLBHLB",
    "sULBLLHLBHLB",
    "sTLLHLBHLB",
    "sHBRHBRHB",
    "sPHBPHB",
    "sUPgPM",
    "sTPgPM",
]


def run(plans, panel, n, seed):
    totals = Counter()
    with ProcessPoolExecutor(10) as pool:
        for a, b, w, t, d in pool.map(
            match,
            [(a, b, n, seed + j * 10000) for a in plans for j, b in enumerate(panel)],
        ):
            totals[a] += (w + t / 2) / n / len(panel)
            if len(plans) == 1:
                print(b, w, t, d)
    for a, r in totals.most_common(20):
        print(a, round(r, 4))


REFINE = (
    "PggP",
    "PggPgM",
    "PgPg",
    "PgMPg",
    "PMggP",
    "MPggP",
    "sMPggP",
    "sPggP",
    "PPgg",
    "Pgg",
    "PggPL",
    "TPggP",
    "UPggP",
    "PggPB",
    "PggPH",
    "PggPW",
    "PggPMM",
    "PggPPg",
    "PgLPg",
    "PggPg",
    "PgPgM",
    "PgsPg",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["screen", "refine", "finalists", "validate"])
    stage = parser.parse_args().stage
    if stage == "screen":
        run(
            [a + f"/{g}/4" for a in BASE for g in (0, 11)],
            ["sPggP/0/4", "sMPgPM/0/4", "sUHPBHPLBHLB/11/4"],
            40,
            100,
        )
    elif stage == "refine":
        run(
            [a + f"/0/{d}" for a in REFINE for d in (3, 4, 5)],
            ["sPggP/0/4", "MPgPM/0/4"],
            48,
            50000,
        )
    elif stage == "finalists":
        run(
            [
                a + f"/0/{d}"
                for a in (
                    "PggPMM",
                    "PggPPg",
                    "PggPgM",
                    "PggP",
                    "PggPg",
                    "sPggP",
                    "PggPPgMM",
                    "PggPM",
                    "PggPMMMM",
                    "sMPggPM",
                )
                for d in (4, 5)
            ],
            ["PggP/0/4", "PggPMM/0/5", "sMCgC/0/4"],
            160,
            90000,
        )

    elif stage == "validate":
        run(
            ["PggPgM/0/4"],
            [
                "PggPgM/0/5",
                "PggPMM/0/4",
                "PggPg/0/4",
                "sPggP/0/4",
                "sMCgC/0/4",
                "sTLLHLBHLB/0/4",
                "sUHPBHPLBHLB/11/4",
                "sTPgPM/0/4",
                "sRgR/0/4",
                "gggggggg/0/4",
            ],
            800,
            200000,
        )


if __name__ == "__main__":
    main()
