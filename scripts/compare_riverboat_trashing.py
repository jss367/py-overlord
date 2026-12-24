"""Compare trashing Stonemason to saving it in the same Action phase."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import random

from dominion.ai.genetic_ai import GeneticAI
from dominion.game.outcome import GameOutcome
from dominion.strategy.strategies.riverboat_panic import (
    _cash,
    _menu,
    create_soothsayer_ronin_double_plaza,
)
from scripts.compare_riverboat_decisions import MASON
from scripts.compare_riverboat_seven import summarize
from scripts.search_riverboat_engines import Trial, engines
from scripts.search_riverboat_panic import BROKER, SHRINE, deal


def can_split(state, p):
    return (
        state.supply["Province"] <= 4
        and state.supply["Duchy"] >= 2
        and "Gold" in _menu(p.hand)
        and _cash(p) < 8
    )


class Keep(GeneticAI):
    """Protect the Mason from one trasher for the rest of this Action phase."""

    def __init__(self, strategy, source):
        super().__init__(strategy)
        self.source = source

    def choose_action(self, state, choices):
        p = state.current_player
        menu = _menu(choices)
        if self.source == BROKER and BROKER in menu and MASON in menu:
            if can_split(state, p):
                return menu[MASON]
            food = _menu(p.hand)
            food.pop(MASON)
            if not self.strategy._broker(food):
                choices = [c for c in choices if not c or c.name != BROKER]
        return super().choose_action(state, choices)

    def choose_card_to_trash(self, state, choices):
        if state.current_player.in_play[-1].name == self.source:
            choices = [c for c in choices if not c or c.name != MASON]
        return super().choose_card_to_trash(state, choices)


def save_mason(state, source):
    """Fork immediately before the observed Action, including plays after drawing."""
    rng = random.getstate()
    try:
        branch = deepcopy(state)
        branch._choosing_main_action_phase = False
        # GameState copies share AIs. Replace both to avoid observing nested forks.
        for player in branch.players:
            player.ai = GeneticAI(player.ai.strategy)
        p = branch.current_player
        original = p.ai
        p.ai = Keep(original.strategy, source)
        branch.play_turn()
        p.ai = original
        while not branch.is_game_over():
            branch.play_turn()
        return GameOutcome.from_state(branch)
    finally:
        random.setstate(rng)


class Observe(GeneticAI):
    def __init__(self, strategy, forks):
        super().__init__(strategy)
        self.forks = forks

    def choose_action(self, state, choices):
        action = super().choose_action(state, choices)
        if state.phase != "action" or not action or action.name not in (SHRINE, BROKER):
            return action
        p = state.current_player
        if MASON not in _menu(p.hand):
            return action
        left = state.supply["Province"]
        if action.name == SHRINE:
            # Shrine only reaches Stonemason after Curses and Estates.
            if left <= 3 or sum(c.name in ("Curse", "Estate") for c in p.hand) >= 2:
                return action
            group = "Shrine with Broker" if p.count(BROKER) else "Shrine without Broker"
        elif can_split(state, p):
            group = "Broker vs immediate split"
        elif left > 4:
            group = "Broker early"
        elif state.supply["Duchy"] < 2:
            group = "Broker late, fewer than two Duchies"
        else:
            group = "Broker late, no immediate split"
        outcome = save_mason(state, action.name)
        self.forks.append(
            (state.current_player_index, action.name, group, p.count(MASON), outcome)
        )
        return action


def trashing(seed):
    broker = Trial(**engines()["instead/8"])
    state, _ = deal((broker, create_soothsayer_ronin_double_plaza()), seed, seed % 2)
    forks = []
    for player in state.players:
        player.ai = Observe(player.ai.strategy, forks)
    while not state.is_game_over():
        state.play_turn()
    original = GameOutcome.from_state(state)
    rows = defaultdict(list)
    for seat, source, group, copies, outcome in forks:
        change = original.win_share(seat) - outcome.win_share(seat)
        for name in (source, group, group + (" last" if copies == 1 else " spare")):
            rows[name].append(change)
    return rows, int(original.truncated) + sum(
        outcome.truncated for *_, outcome in forks
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--games", type=int, default=8000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        data = summarize(pool, trashing, 420000, args.games)
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
