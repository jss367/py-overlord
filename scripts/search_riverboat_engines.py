"""Challenge Soothsayer and Ronin with engines and isolated decision changes."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import fmean

from dominion.strategy.strategies.riverboat_panic import (
    DoublePlazaPlan,
    PLAZA_ALTERNATIVES,
    create_soothsayer_ronin_double_plaza,
    _cash,
    _menu,
    _pick,
)
from scripts.compare_riverboat_decisions import MASON, PLAN
from scripts.search_riverboat_panic import (
    BROKER,
    BUTCHER,
    ENVOY,
    PLAZA,
    RONIN,
    SHRINE,
    SOOTH,
    matches,
)

LATE = (PLAZA, "Gold")
SUPPORT = PLAZA_ALTERNATIVES
CORE = (SOOTH, SHRINE, RONIN)
TAIL = (PLAZA, BUTCHER, PLAZA)


class Trial(DoublePlazaPlan):
    """Stateless variants for the paired search. Unspecified choices follow the guide."""

    def __init__(
        self,
        *,
        six=(),
        food="shrine",
        draw="normal",
        split=True,
        single=False,
        **changes,
    ):
        super().__init__(six=six, single=single, **{**PLAN, **changes})
        self.food = food
        self.draw = draw
        self.split = split

    def _broker(self, hand):
        if self.food == "copper":
            return _pick(hand, MASON, "Copper", "Curse", "Estate")
        if self.food == "junk":
            return _pick(hand, MASON, "Curse", "Estate", "Copper")
        return super()._broker(hand)

    def choose_action(self, state, player, choices):
        if not self.split:
            # Continue plays its own gain directly and remains available.
            choices = [c for c in choices if c and c.name != MASON]
        menu = _menu(choices)
        if BROKER in menu and MASON in _menu(player.hand):
            return menu[BROKER]
        if self.draw != "normal" and ENVOY in menu and PLAZA not in menu:
            cash = _cash(player)
            remaining = len(player.deck) + len(player.discard)
            if self.draw == "eager":
                if remaining >= 3 and (player.actions > 1 or cash < 5):
                    return menu[ENVOY]
            elif (
                cash >= 8
                or remaining < 4
                or (cash >= 5 and state.supply["Province"] <= 4)
            ):
                choices = [c for c in choices if c and c.name != ENVOY]
        return super().choose_action(state, player, choices)


def engines():
    options = {}
    for family, build in {
        "pure": (ENVOY, PLAZA, ENVOY, PLAZA, PLAZA, ENVOY, PLAZA),
        "early": (ENVOY, PLAZA, SOOTH, PLAZA, ENVOY, PLAZA, BUTCHER, PLAZA),
        "attack": (SOOTH, PLAZA, ENVOY, PLAZA, BUTCHER, ENVOY, PLAZA, SOOTH),
        "thin": (SOOTH, SHRINE, PLAZA, ENVOY, PLAZA, BUTCHER, ENVOY, PLAZA),
        "swap": (SOOTH, SHRINE, ENVOY, SOOTH, *TAIL),
        "hybrid": (*CORE, ENVOY, *TAIL, SOOTH, ENVOY, PLAZA),
        "late": (*CORE, SOOTH, PLAZA, ENVOY, BUTCHER, PLAZA),
        "broker": (*CORE, BROKER, SOOTH, *TAIL),
        "instead": (*CORE, BROKER, *TAIL),
        "early-broker": (SOOTH, SHRINE, BROKER, RONIN, SOOTH, *TAIL),
        "broker-draw": (SOOTH, BROKER, PLAZA, BUTCHER, PLAZA, SOOTH, BROKER),
        "both": (SOOTH, SHRINE, PLAZA, ENVOY, BROKER, PLAZA, BUTCHER, ENVOY),
    }.items():
        base = dict(build=build, opening=SHRINE if SHRINE in build else PLAZA)
        if BROKER in build:
            variants = [
                dict(food=food, **settings)
                for food in ("shrine", "copper", "junk")
                for settings in (
                    dict(),
                    dict(mason=7),
                    dict(mason=7, six=SUPPORT, keep=6),
                )
            ]
        else:
            variants = [
                dict(draw=draw, **settings)
                for draw in ("normal", "careful", "eager")
                for settings in (
                    dict(),
                    dict(mason=6, green=8),
                    dict(mason=7, six=SUPPORT),
                )
            ]
        for i, variant in enumerate(variants):
            options[f"{family}/{i}"] = {**base, **variant}
    return options


def decisions():
    return {
        "six": dict(six=SUPPORT),
        "six-no-split": dict(six=SUPPORT, split=False),
        "six-late": dict(six=LATE),
        "six-seven": dict(six=SUPPORT, mason=7),
        "six-broker": dict(
            six=SUPPORT, build=(*CORE, BROKER, SOOTH, *TAIL), food="copper"
        ),
        "six-envoy": dict(
            six=SUPPORT, build=(*CORE, ENVOY, SOOTH, *TAIL), draw="careful"
        ),
        "add-broker": dict(build=(*CORE, BROKER, SOOTH, *TAIL), food="copper"),
        "late-broker": dict(
            build=(*CORE, SOOTH, PLAZA, BROKER, BUTCHER, PLAZA), food="copper"
        ),
    }


def evaluate(pool, options, first, pairs, opponent=PLAN):
    from dominion.analysis.seed_stats import t_interval

    challengers = {name: Trial(**opts) for name, opts in options.items()}
    rows = {}
    for name, _, shares, stats in matches(
        pool, challengers, {"guide": opponent}, first, pairs
    ):
        rows[name] = dict(
            share=fmean(shares),
            interval=t_interval(shares),
            truncated=stats["truncated"],
            plays={card: stats[f"played {card}"] for card in (ENVOY, BROKER)},
            gains={card: stats[card] for card in (PLAZA, ENVOY, BROKER, MASON)},
        )
        print(
            name,
            *(round(100 * v, 2) for v in (fmean(shares), *t_interval(shares))),
            stats["truncated"],
            *(round(v / (2 * pairs), 2) for v in rows[name]["plays"].values()),
            flush=True,
        )
    return rows


def shortlist(rows, n):
    pool = engines()
    result = {}
    for family in dict.fromkeys(name.split("/")[0] for name in rows):
        group = [k for k in rows if k.startswith(family + "/")]
        for key in sorted(group, key=lambda k: -rows[k]["share"])[:n]:
            result[key] = pool[key]
    return result


def compare(pool, options, first, pairs, opponent=PLAN):
    results = evaluate(pool, options, first, pairs, opponent)
    return dict(first_seed=first, pairs=pairs, options=options, results=results)


def head_to_head(pool, finalists):
    # Compare the Ronin hybrids to the new rule with another set of deals.
    hybrids = {
        key: config for key, config in finalists.items() if RONIN in config["build"]
    }
    return compare(pool, hybrids, 250000, 1000, create_soothsayer_ronin_double_plaza())


def run(pool):
    screen = evaluate(pool, engines(), 200000, 56)
    playoff = evaluate(pool, shortlist(screen, 2), 210000, 200)
    finalists = shortlist(playoff, 1)
    return dict(
        selection={
            stage: dict(
                shares={k: v["share"] for k, v in rows.items()},
                truncated=sum(v["truncated"] for v in rows.values()),
            )
            for stage, rows in (("screen", screen), ("playoff", playoff))
        },
        decisions=compare(pool, decisions(), 220000, 1000),
        engines=compare(pool, finalists, 230000, 600),
        limit=compare(
            pool, {"one-mason": dict(six=SUPPORT, single=True)}, 240000, 2000
        ),
        versus_double_plaza=head_to_head(pool, finalists),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        data = run(pool)
    if args.output:
        args.output.write_text(json.dumps(data, indent=2) + "\n")
