"""Replay single decisions from two-player Bounty Hunter and Displace games.

Take the first eligible position per question per game. Reuse its deck order,
seat and random state for every option, then resume the original game unchanged.
The summaries pair each option against the first one in its group.
"""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import random
from statistics import fmean

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.seed_stats import t_interval
from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.game.outcome import GameOutcome
from dominion.strategy.strategies.bounty_hunter_displace import (
    BountyHunterDisplace,
    _cash,
    _menu,
)
from dominion.ways.registry import get_way
from scripts.compare_displace_animal_fair import BOARD, Support

BUILD = (
    "Silver",
    "Supplies",
    "Hunting Lodge",
    "Displace",
    "Paddock",
    "Gatekeeper",
    "Falconer",
    "Duchy",
)
GAMBLES = ("Gamble Silver", "Gamble Supplies")
FALLBACKS = ("Supplies", "Silver", "Camel Train")


class Lodge(BountyHunterDisplace):
    """Use the extra Actions and redraw hands that cannot score or draw further."""

    def choose_action(self, state, player, choices):
        return _menu(choices).get("Hunting Lodge") or super().choose_action(
            state, player, choices
        )

    def should_discard_for_hunting_lodge(self, state, player):
        hand = _menu(player.hand)
        if {"Horse", "Wayfarer"} & hand.keys():
            return False
        if "Displace" in hand and ("Gold" in hand or "Province" in hand):
            return False
        cash = _cash(player)
        if "Bounty Hunter" in hand and self._hunter_target(
            state, player, hand["Bounty Hunter"]
        ):
            cash += 3
        cash += 2 * sum(c.name in ("Displace", "Camel Train") for c in player.hand)
        return cash < (5 if state.supply["Province"] <= 4 else 6)


class Decision(GeneticAI):
    """Change just the current Action or Buy phase."""

    def __init__(self, play):
        super().__init__(BountyHunterDisplace())
        self.play = play

    def choose_action(self, state, choices):
        if self.play in ("draw", "no Silver", "Wayfarer as Sheep"):
            return _menu(choices)["Wayfarer"]
        return _menu(choices)["Displace"]

    def choose_way(self, state, card, ways):
        if state.phase == "buy":
            return super().choose_way(state, card, ways)
        if self.play in ("Sheep", "Wayfarer as Sheep"):
            return _menu(ways)["Way of the Sheep"]
        return None

    def choose_displace_exile(self, state, player, choices):
        return _menu(choices)[
            self.play if self.play in ("Wayfarer", "Gold") else "Camel Train"
        ]

    def choose_free_gain(self, state, player, choices, context):
        return _menu(choices)[
            "Province" if self.play in ("Wayfarer", "Gold") else self.play
        ]

    def should_gain_silver_for_wayfarer(self, state, player):
        return self.play != "no Silver" and super().should_gain_silver_for_wayfarer(
            state, player
        )

    def should_discard_exiled_copies(self, state, player, gained_card):
        if self.play == "leave exiled" and gained_card.name == "Wayfarer":
            return False
        return super().should_discard_exiled_copies(state, player, gained_card)

    def choose_buy(self, state, choices):
        options = _menu(choices)
        if self.play == "pass":
            return None
        if self.play == "skip":
            return super().choose_buy(
                state, [c for c in choices if c and c.name != "Wayfarer"]
            )
        if self.play == "leave exiled":
            return options["Wayfarer"]
        if self.play.startswith("Gamble"):
            if "Gamble" not in state.current_player.bought_this_turn:
                return options["Gamble"]
            if self.play == "Gamble Estate":
                return options.get("Estate")
            if self.play == "Gamble Duchy":
                return super().choose_buy(state, choices)
            if "Gold" in options:
                return options["Gold"]
            return options[self.play.removeprefix("Gamble ")]
        return options[self.play]


def replay(state, play):
    branch = deepcopy(state)
    seat = state.current_player_index
    # A state copy normally shares its players' AIs. Replace the acting AI
    # on the copy, then let the regular player finish the game.
    branch.current_player.ai = Decision(play)
    branch.play_turn()
    if play == "Hunting Lodge":
        strategy = Lodge()
    elif play in ("Paddock", "Gatekeeper", "Falconer"):
        strategy = Support(play)
    else:
        strategy = BountyHunterDisplace()
    branch.players[seat].ai = GeneticAI(strategy)
    bought_province = False
    if play == "draw":
        branch.handle_treasure_phase()
        branch.handle_buy_phase()
        bought_province = "Province" in branch.current_player.bought_this_turn
    while not branch.is_game_over():
        branch.play_turn()
    result = GameOutcome.from_state(branch)
    if result.truncated:
        raise RuntimeError("Replay reached the turn limit")
    return result.win_share(seat), bought_province


def compare(state, plays):
    """Keep later positions independent of which replays ran first."""
    rng = random.getstate()
    results = {}
    try:
        for play in plays:
            random.setstate(rng)
            results[play], bought = replay(state, play)
            if play == "draw":
                results["bought Province after draw"] = bought
    finally:
        random.setstate(rng)
    return results


def action_choices(state, rows):
    player = state.current_player
    hand = _menu(player.hand)
    left = state.supply["Province"]
    # Exclude hands where drawing or thinning first changes the decision.
    if "Horse" in hand or "Bounty Hunter" in hand:
        return
    if "Displace" not in hand:
        cash = _cash(player)
        if "sheep" not in rows and "Wayfarer" in hand and cash in (6, 7) and left > 1:
            stage = "late" if left <= 4 else "early"
            rows["sheep"] = (
                f"{stage} ${cash}",
                compare(state, ["Wayfarer as Sheep", "draw", "no Silver"]),
            )
        return
    if (
        "upgrade" not in rows
        and 7 <= player.turns_taken <= 9
        and "Wayfarer" in hand
        and "Gold" in hand
        and left > 1
    ):
        rows["upgrade"] = (
            f"turn {player.turns_taken}",
            compare(state, ["Wayfarer", "Gold", "draw"]),
        )
    if (
        "camel" not in rows
        and "Camel Train" in hand
        and not {"Gold", "Wayfarer", "Province"} & hand.keys()
        and state.supply["Duchy"]
    ):
        stage = "early" if left > 5 else "late"
        rows["camel"] = (
            f"{stage} ${_cash(player)}",
            compare(state, ["Sheep", "Duchy", "Silver", "Supplies", "Hunting Lodge"]),
        )


def buy_choices(state, rows, displaced):
    player = state.current_player
    left = state.supply["Province"]
    two = "two" not in rows and left == 3 and player.coins == 2
    replace = "replace" not in rows and any(c in displaced for c in player.exile)
    five = (
        player.coins == 5
        and ("five" not in rows or ("timing" not in rows and left >= 5))
        and any(
            c.name == "Displace" and c not in player.exile for c in player.all_cards()
        )
    )
    if not (two or replace or five):
        return
    choices = state._get_affordable_cards(player)
    options = _menu(choices)
    if two and {"Estate", "Supplies", "Gamble"} <= options.keys():
        rows["two"] = (
            "0–4" if len(player.deck) < 5 else "5+",
            compare(state, ["Estate", "Supplies", "pass", "Gamble Estate"]),
        )
    normal = player.ai.choose_buy(state, choices)
    if not normal:
        return
    if (
        replace
        and normal.name == "Wayfarer"
        and state.get_card_cost(player, normal) == 3
    ):
        rows["replace"] = (
            f"{left} left",
            compare(state, ["Wayfarer", "leave exiled", "skip"]),
        )
    if not five or not {"Silver", "Supplies", "Duchy", "Gamble"} <= options.keys():
        return

    known = "Horse" in player.gained_cards_this_turn and "Supplies" in _menu(
        player.in_play
    )
    if left >= 5:
        plays = BUILD if normal.name in BUILD else (normal.name, *BUILD)
        if not known:
            plays += GAMBLES
    elif normal.name == "Duchy":
        plays = ("Duchy", "Silver", "Supplies", "Hunting Lodge")
        if not known:
            plays += ("Gamble Duchy",)
    else:
        return
    # The first $5 may have a discounted Wayfarer available. Track the
    # first ordinary fallback separately to isolate the Duchy timing question.
    timing = "timing" not in rows and left >= 5 and normal.name in FALLBACKS
    if "five" in rows and not timing:
        return
    scores = compare(state, plays)
    if "five" not in rows:
        rows["five"] = (f"{normal.name}, {'Horse' if known else 'unknown'}", scores)
    if timing:
        names = ["Duchy", "Silver", "Supplies", "Hunting Lodge"]
        if not known:
            names.append("Gamble Supplies")
        rows["timing"] = (f"{left} left", {k: scores[k] for k in names})


def simulate(seed):
    random.seed(seed)
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.initialize_game(
        [GeneticAI(BountyHunterDisplace()) for _ in range(2)],
        [get_card(n) for n in BOARD.kingdom_cards],
        events=[get_event(n) for n in BOARD.events],
        ways=[get_way(n) for n in BOARD.ways],
    )
    rows = {}
    displaced = set()
    while not state.is_game_over():
        p = state.current_player
        if state.phase == "action":
            action_choices(state, rows)
            before = set(p.exile)
            state.play_turn()
            if "Province" in p.gained_cards_this_turn:
                displaced.update(
                    c for c in p.exile if c.name == "Wayfarer" and c not in before
                )
        else:
            if state.phase == "buy" and state.supply["Province"]:
                buy_choices(state, rows, displaced)
            state.play_turn()
    if GameOutcome.from_state(state).truncated:
        raise RuntimeError(f"Game {seed} reached the turn limit")
    return rows


def summarize(rows):
    for group, samples in sorted(rows.items()):
        print(group, len(samples))
        base = next(iter(samples[0]))
        for play in samples[0]:
            shares = [s[play] for s in samples]
            if play == "bought Province after draw":
                print(f"  {play}: {sum(shares)}/{len(shares)} ({fmean(shares):.2%})")
                continue
            diffs = [s[play] - s[base] for s in samples]
            low, high = t_interval(diffs)
            print(
                f"  {play}: {fmean(shares):.2%}  {fmean(diffs):+.2%} [{low:+.2%}, {high:+.2%}]"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=12000)
    parser.add_argument("--seed", type=int, default=969000000)
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()
    groups = defaultdict(list)

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for results in pool.map(
            simulate,
            range(args.seed, args.seed + args.games),
            chunksize=20,
        ):
            for question, (label, scores) in results.items():
                if question == "timing":
                    if "Gamble Supplies" in scores:
                        groups[question, label + " unknown"].append(scores)
                    scores = {k: v for k, v in scores.items() if k != "Gamble Supplies"}
                groups[question, label].append(scores)
                if question in ("upgrade", "replace", "camel", "sheep", "two"):
                    groups[question, "all"].append(scores)
                if question == "five" and label.startswith(FALLBACKS):
                    common = BUILD + GAMBLES if label.endswith("unknown") else BUILD
                    groups[question, "building, " + label.split(", ")[1]].append(
                        {k: scores[k] for k in common}
                    )
                if question in ("camel", "sheep"):
                    groups[question, label.split()[0]].append(scores)
                if question == "sheep":
                    groups[question, label.split()[1]].append(scores)
    summarize(groups)


if __name__ == "__main__":
    main()
