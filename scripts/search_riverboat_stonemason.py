"""Compare Stonemason buying and trashing rules over whole two-player games."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import fmean

from dominion.strategy.strategies.riverboat_panic import (
    _menu,
    create_soothsayer_ronin_double_plaza,
)
from scripts.compare_riverboat_decisions import MASON
from scripts.compare_riverboat_trashing import can_split
from scripts.search_riverboat_engines import Trial, SUPPORT, engines
from scripts.search_riverboat_panic import BROKER, RONIN, SOOTH, matches

DOUBLE = dict(six=SUPPORT, single=True)
RICE = engines()["instead/8"]


class MasonTrial(Trial):
    def __init__(self, *, seven="normal", shrine="normal", broker="normal", **kwargs):
        super().__init__(**kwargs)
        self.seven = seven
        self.shrine = shrine
        self.broker = broker

    def choose_gain(self, state, player, choices):
        target = super().choose_gain(state, player, choices)
        if (
            self.seven == "normal"
            or state.phase != "buy"
            or not target
            or player.coins + player.coin_tokens != 7
            or state.supply["Province"] <= 4
            or not state.supply[SOOTH]
            or not state.supply[RONIN]
        ):
            return target
        sooth, ronin = player.count(SOOTH), player.count(RONIN)
        if (
            self.seven == "always"
            or (self.seven == "neither" and not (sooth or ronin))
            or (self.seven == "missing" and not (sooth and ronin))
        ):
            return _menu(choices).get(MASON, target)
        return target

    def choose_free_gain(self, state, player, choices, context):
        if (
            self.seven != "normal"
            and context.source == MASON
            and context.sacrificed is None
        ):
            menu = _menu(choices)
            # The Broker control can also overpay for two different missing $5s.
            # Keep those gains intact once both Soothsayer and Ronin are owned.
            if context.gain_number == 1:
                if (
                    self.seven == "always"
                    or not player.count(SOOTH)
                    or not player.count(RONIN)
                ) and SOOTH in menu:
                    return menu[SOOTH]
            elif (
                context.previous_gain
                and context.previous_gain.name == SOOTH
                and RONIN in menu
            ):
                return menu[RONIN]
        return super().choose_free_gain(state, player, choices, context)

    def save_from_broker(self, state, player):
        return (
            self.broker == "always"
            or (
                self.broker == "late"
                and state.supply["Province"] <= 4
                and state.supply["Duchy"] >= 2
            )
            or (self.broker == "split" and can_split(state, player))
        )

    def choose_action(self, state, player, choices):
        menu = _menu(choices)
        if BROKER in menu and MASON in menu and self.save_from_broker(state, player):
            if can_split(state, player):
                return menu[MASON]
            food = _menu(player.hand)
            food.pop(MASON)
            if not self._broker(food):
                choices = [c for c in choices if c and c.name != BROKER]
        return super().choose_action(state, player, choices)

    def choose_trash(self, state, player, choices):
        if None in choices:
            protect = self.shrine == "always" or (
                self.shrine == "last" and player.count(MASON) == 1
            )
        else:
            protect = player.in_play[-1].name == BROKER and self.save_from_broker(
                state, player
            )
        if protect:
            choices = [c for c in choices if not c or c.name != MASON]
        return super().choose_trash(state, player, choices)


def compare(pool, options, opponent, first, pairs):
    from dominion.analysis.seed_stats import t_interval

    results = {}
    candidates = {k: MasonTrial(**v) for k, v in options.items()}
    for name, _, shares, stats in matches(
        pool, candidates, {"control": opponent}, first, pairs
    ):
        results[name] = dict(
            share=fmean(shares),
            interval=t_interval(shares),
            truncated=stats["truncated"],
            wins=stats["win"],
            ties=stats["tie"],
        )
        print(
            name,
            *(round(x * 100, 2) for x in (fmean(shares), *t_interval(shares))),
            stats["truncated"],
            flush=True,
        )
    return dict(first_seed=first, pairs=pairs, options=options, results=results)


def run(pool):
    double = create_soothsayer_ronin_double_plaza()
    rice = Trial(**RICE)
    ordinary = {
        name: dict(DOUBLE, seven=name) for name in ("neither", "missing", "always")
    }
    ordinary["usual pairs"] = dict(DOUBLE, mason=7)
    feeding = {name: dict(RICE, broker=name) for name in ("always", "late", "split")}
    for name in ("always", "last"):
        ordinary[f"shrine {name}"] = dict(DOUBLE, shrine=name)
        feeding[f"shrine {name}"] = dict(RICE, shrine=name)
    return dict(
        double=compare(pool, ordinary, double, 440000, 1000),
        rice=compare(pool, feeding, rice, 450000, 1000),
    )


def validate(pool):
    # New deals after choosing the conditional overpay and protecting Stonemason
    # from River Shrine. Evaluate the same rules with a dedicated Broker plan.
    double = create_soothsayer_ronin_double_plaza()
    rice = Trial(**RICE)
    options = {
        "neither and keep": dict(DOUBLE, seven="neither", shrine="always"),
        "missing and keep": dict(DOUBLE, seven="missing", shrine="always"),
        "broker and keep": dict(RICE, shrine="always"),
    }
    return dict(
        double=compare(pool, options, double, 460000, 1500),
        rice=compare(
            pool,
            {"pair and keep": dict(RICE, seven="missing", shrine="always")},
            rice,
            470000,
            1500,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        data = validate(pool) if args.validate else run(pool)
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
