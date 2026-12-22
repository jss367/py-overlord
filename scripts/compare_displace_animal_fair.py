"""Run paired matches on the two-player Displace and Animal Fair board."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import random
from runpy import run_path
from statistics import fmean

import cloudpickle

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.challenge_matches import Match, compare_control, verdict
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.game.outcome import GameOutcome
from dominion.strategy.strategies.big_money import create_big_money_late_points
from dominion.strategy.strategies.bounty_hunter_displace import (
    BountyHunterDisplace,
    _cash,
    _menu,
    _pick,
)
from dominion.ways.registry import get_way


BOARD = load_board(
    Path(__file__).resolve().parents[1] / "boards/displace_animal_fair.txt"
)


class Guide(BountyHunterDisplace):
    """Combine the guide's follow-up decisions without changing the original."""

    def choose_gain(self, state, player, choices):
        normal = super().choose_gain(state, player, choices)
        left = state.supply["Province"]
        if player.coins == 2 and left == 3:
            # A new Supplies can make the next hand only if we shuffle now.
            behind = (
                player.get_victory_points()
                < state.opponents_in_order(player)[0].get_victory_points()
            )
            name = "Supplies" if len(player.deck) < 5 and behind else "Estate"
            return _menu(choices).get(name, normal)

        if player.coins != 5 or left <= 4:
            return normal
        if normal and normal.name in ("Wayfarer", "Bounty Hunter", "Displace"):
            return normal
        live = Counter(c.name for c in player.all_cards() if c not in player.exile)
        if not live["Displace"]:
            return normal
        options = _menu(choices)
        if left <= 7 and "Duchy" in options:
            return options["Duchy"]
        if (
            "Gamble" in options
            and "Gamble" not in player.bought_this_turn
            and "Supplies" not in _menu(player.in_play)
        ):
            return options["Gamble"]
        name = "Supplies" if live["Supplies"] < 2 else "Silver"
        return options.get(name, normal)

    def _use_displace(self, state, player, displace):
        if (
            state.supply["Province"] <= 5
            and state.supply["Duchy"]
            and _cash(player) in (3, 4)
        ):
            target = self.choose_displace_exile(
                state, player, [c for c in player.hand if c is not displace]
            )
            if target and target.name == "Camel Train":
                return True
        return super()._use_displace(state, player, displace)

    def choose_way(self, state, player, card, ways):
        if card.name == "Wayfarer" and state.phase == "action":
            cash = _cash(player)
            left = state.supply["Province"]
            if (cash == 6 and left >= 5) or (cash == 7 and left > 1):
                return None
        return super().choose_way(state, player, card, ways)


class Support(BountyHunterDisplace):
    """Take an extra $5 card before Displace. Give it a chance to be played."""

    def __init__(self, card, **kwargs):
        super().__init__(**kwargs)
        self.card = card

    def choose_gain(self, state, player, choices):
        normal = super().choose_gain(state, player, choices)
        if normal and normal.name in ("Province", "Duchy", "Estate", "Bounty Hunter"):
            return normal
        if self.card and player.coins == 5 and not player.count(self.card):
            return _menu(choices).get(self.card, normal)
        return normal

    def choose_action(self, state, player, choices):
        normal = super().choose_action(state, player, choices)
        if normal and normal.name in ("Bounty Hunter", "Horse", "Displace"):
            return normal
        return _menu(choices).get(self.card, normal)

    def should_discard_for_hunting_lodge(self, state, player):
        return _cash(player) < 6 and not _pick(
            _menu(player.hand), "Wayfarer", "Displace", "Animal Fair", "Horse"
        )

    def choose_free_gain(self, state, player, choices, context):
        if context.source == "Falconer":
            menu = _menu(choices)
            if state.supply["Province"] <= 2 and "Estate" in menu:
                return menu["Estate"]
            return _pick(menu, "Silver", "Supplies")
        return super().choose_free_gain(state, player, choices, context)


class Fair(Support):
    """Use an Action as payment. Optionally use Camel Trains to empty a pile."""

    def __init__(self, drain=None, *, lodge=True, **kwargs):
        super().__init__("Hunting Lodge" if lodge else None, **kwargs)
        self.drain = drain

    def choose_gain(self, state, player, choices):
        options = _menu(choices)
        normal = super().choose_gain(state, player, choices)
        if normal and normal.name in ("Province", "Duchy", "Estate", "Bounty Hunter"):
            return normal
        if self.drain and player.turns_taken <= 2 and player.coins == 3:
            return options.get("Camel Train", normal)
        if "Animal Fair" in options and (
            player.coins >= 7
            or _pick(_menu(player.hand), "Camel Train", "Bounty Hunter", "Horse")
        ):
            if self.drain or not player.count("Animal Fair"):
                return options["Animal Fair"]
        if self.drain and player.coins < 5:
            if player.count("Camel Train") < 2 and "Camel Train" in options:
                return options["Camel Train"]
            if self.drain == "Supplies" and "Supplies" in options:
                return options["Supplies"]
        return normal

    def choose_animal_fair_payment(self, state, player, actions, can_pay_coins):
        if not can_pay_coins or player.buys > 1:
            return _pick(_menu(actions), "Camel Train", "Horse", "Bounty Hunter")
        return None

    def choose_camel_train_exile(self, state, player, choices):
        return _pick(_menu(choices), self.drain, "Animal Fair", "Gold")

    def choose_action(self, state, player, choices):
        normal = super().choose_action(state, player, choices)
        if normal and normal.name in ("Horse", "Bounty Hunter", "Hunting Lodge"):
            return normal
        hand = _menu(choices)
        if "Animal Fair" in hand and (player.actions > 1 or _cash(player) >= 4):
            return hand["Animal Fair"]
        if normal and normal.name == "Camel Train" and _cash(player) < 4:
            if not self.drain or any(c.name == "Animal Fair" for c in player.exile):
                return None
        return normal or hand.get("Animal Fair")

    def choose_way(self, state, player, card, ways):
        if self.drain and card.name == "Camel Train" and _cash(player) < 6:
            return None
        return super().choose_way(state, player, card, ways)


class Observed(GeneticAI):
    def __init__(self, strategy):
        super().__init__(strategy)
        self.upgrades = Counter()

    def choose_free_gain(self, state, player, choices, context):
        choice = super().choose_free_gain(state, player, choices, context)
        if context.source == "Displace" and choice:
            self.upgrades[f"{context.sacrificed.name} to {choice.name}"] += 1
            if choice.name == "Province":
                self.province_source = context.sacrificed.name
        return choice


def record_turn(stats, player):
    gains = player.gained_cards_this_turn
    buys = player.bought_this_turn
    stats.update(gains)
    stats["Gamble"] += buys.count("Gamble")
    stats["province_purchases"] += buys.count("Province")
    stats["multiple_provinces"] += gains.count("Province") >= 2
    stats["two_purchases"] += buys.count("Province") >= 2
    stats["province_and_duchy"] += "Province" in gains and "Duchy" in gains
    # Gamble refunds its Buy, so omit Events when counting additional cards.
    stats["extra_card_bought"] += len(buys) - buys.count("Gamble") >= 2
    if "Province" in gains and not stats["first_province"]:
        stats["first_province"] = player.turns_taken


def play(pair, seed, seat):
    random.seed(seed)
    ais = [Observed(deepcopy(strategy)) for strategy in pair]
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.initialize_game(
        ais[::-1] if seat else ais,
        [get_card(n) for n in BOARD.kingdom_cards],
        events=[get_event(n) for n in BOARD.events],
        ways=[get_way(n) for n in BOARD.ways],
    )
    stats = [Counter(), Counter()]
    while not state.is_game_over():
        player = state.current_player
        row = stats[ais.index(player.ai)]
        if state.phase == "buy":
            row["extra_buy_available"] += player.buys > 1
        if state.phase == "cleanup":
            record_turn(row, player)
            if (
                player.gained_cards_this_turn.count("Province")
                > player.bought_this_turn.count("Province")
                >= 1
            ):
                row[f"double via {player.ai.province_source}"] += 1
        state.play_turn()
    result = GameOutcome.from_state(state)
    if result.truncated:
        raise ValueError(f"Unfinished game at {seed=}, {seat=}")
    for i, (row, ai) in enumerate(zip(stats, ais)):
        row.update(ai.upgrades)
        row["turns"] = result.turns_taken[seat ^ i]
        row["score"] = result.scores[seat ^ i]
        row["games_with_double"] = int(bool(row["multiple_provinces"]))
        row["games_with_extra_buy"] = int(bool(row["extra_buy_available"]))
        row["games_with_province"] = int(bool(row["Province"]))
    return result.win_share(seat), stats


def chunk(job):
    payload, seeds = job
    pair = cloudpickle.loads(payload)
    totals = [Counter(), Counter()]
    shares, ties = [], 0
    for seed in seeds:
        scores = []
        for seat in (0, 1):
            share, rows = play(pair, seed, seat)
            ties += share == 0.5
            scores.append(share)
            for total, row in zip(totals, rows):
                total.update(row)
        shares.append(fmean(scores))
    return shares, totals, ties


def compare(pool, opponents, first_seed, pairs):
    parts = [
        range(i, min(i + 8, first_seed + pairs))
        for i in range(first_seed, first_seed + pairs, 8)
    ]
    payloads = [cloudpickle.dumps(pair) for pair in opponents.values()]
    results = pool.map(chunk, ((p, part) for p in payloads for part in parts))
    matches = {}
    for label in opponents:
        totals = [Counter(), Counter()]
        scores, ties = [], 0
        for _ in parts:
            shares, rows, tied = next(results)
            scores.extend(shares)
            ties += tied
            for total, row in zip(totals, rows):
                total.update(row)
        left, right = totals
        match = Match(
            tuple(scores), (left["score"] - right["score"]) / (2 * pairs), ties, 0
        )
        matches[label] = match
        print(
            json.dumps(
                dict(
                    match=label,
                    first_seed=first_seed,
                    **verdict(match),
                    left=left,
                    right=right,
                )
            ),
            flush=True,
        )

    return matches


def compare_guide(pool, pairs, blind_path):
    original, revised = BountyHunterDisplace(), Guide()
    opponents = {"guide vs original": (revised, original)}
    if blind_path:
        blind = run_path(str(blind_path))["create_recommendation"]()
        opponents["original vs blind"] = (original, blind)
        opponents["guide vs blind"] = (revised, blind)
    matches = compare(pool, opponents, 971000000, pairs)
    if blind_path:
        old, new = matches["original vs blind"], matches["guide vs blind"]
        print(
            json.dumps(
                dict(
                    match="change vs blind",
                    difference=new.share - old.share,
                    **compare_control(old, new),
                )
            )
        )


def screen():
    benchmark = BountyHunterDisplace(golds=2, gamble=(), horse_money=False)
    pool = {
        f"{gold} Gold, Duchy at {duchy}, Gamble {risk}": BountyHunterDisplace(
            golds=gold, duchies=duchy, gamble=risk, horse_money=False
        )
        for gold in (2, 3, 4, 99)
        for duchy in (4, 5)
        for risk in ((), (7,), (4, 7))
    }
    pool.update(
        {
            name: Support(name, horse_money=False)
            for name in ("Paddock", "Falconer", "Gatekeeper", "Hunting Lodge")
        }
    )
    pool.update(
        {
            "one Fair": Fair(horse_money=False),
            "drain Supplies": Fair("Supplies", horse_money=False),
            "drain Animal Fair": Fair("Animal Fair", horse_money=False),
        }
    )
    return {label: (strategy, benchmark) for label, strategy in pool.items()}


def refinement():
    return {
        f"Gold {gold}, Supplies {supplies}, Horse money {horse}, Estate {estate} vs Gold {rival}": (
            BountyHunterDisplace(
                golds=gold, supplies=supplies, horse_money=horse, estates=estate
            ),
            BountyHunterDisplace(golds=rival, horse_money=False),
        )
        for gold in (2, 3)
        for supplies in (2, 3)
        for horse in (False, True)
        for estate in (2, 3)
        for rival in (2, 3)
    }


def validation(blind_path):
    blind = run_path(str(blind_path))["create_recommendation"]()
    winner = BountyHunterDisplace()
    opponents = {
        "blind": blind,
        "money": create_big_money_late_points(),
        "no upgrade": BountyHunterDisplace(upgrade=False),
        "always draw Horse": BountyHunterDisplace(horse_money=False),
        "no Gamble": BountyHunterDisplace(gamble=()),
        "no Camel Train": BountyHunterDisplace(camel=False),
        "two Wayfarers": BountyHunterDisplace(wayfarers=2),
        "earlier upgrade": BountyHunterDisplace(golds=2),
        "one Fair without Lodge": Fair(lodge=False),
        "one Fair": Fair(),
        "drain Supplies": Fair("Supplies"),
        "drain Animal Fair": Fair("Animal Fair"),
    }
    matches = {label: (winner, other) for label, other in opponents.items()}
    for label in ("drain Supplies", "drain Animal Fair"):
        matches[label + " mirror"] = (opponents[label], opponents[label])
    return matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--pairs", type=int)
    parser.add_argument(
        "--guide",
        action="store_true",
        help="Play the revised guide against the original. Add --blind to compare both against the search winner.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refine", action="store_true")
    mode.add_argument(
        "--blind", type=Path, help="Validate against this blind strategy.py and rivals"
    )
    args = parser.parse_args()
    if args.guide and args.refine:
        parser.error("--guide and --refine are separate comparisons")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if args.guide:
            compare_guide(pool, args.pairs or 5000, args.blind)
        elif args.blind:
            compare(pool, validation(args.blind), 963000000, args.pairs or 1200)
        elif args.refine:
            compare(pool, refinement(), 97000, args.pairs or 320)
        else:
            compare(pool, screen(), 82000, args.pairs or 420)


if __name__ == "__main__":
    main()
