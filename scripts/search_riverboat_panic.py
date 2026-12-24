"""Paired comparisons on the two-player Riverboat and Panic board."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
from statistics import fmean

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.game.outcome import GameOutcome
from dominion.prophecies.registry import get_prophecy
from dominion.strategy.strategies.big_money import create_big_money_late_points
from dominion.strategy.strategies.riverboat_panic import RiverboatPanic

BOARD = load_board(Path(__file__).resolve().parents[1] / "boards/riverboat_panic.txt")
SOOTH, BUTCHER, PLAZA = "Soothsayer", "Butcher", "Plaza"
SHRINE, POET, BOAT = "River Shrine", "Poet", "Riverboat"
RONIN, ENVOY, BROKER = "Ronin", "Imperial Envoy", "Rice Broker"


def plans():
    core = (SOOTH, BUTCHER, PLAZA, SOOTH, BUTCHER, PLAZA)
    return {
        "money": None,
        "sooth": dict(build=(SOOTH,), opening="Silver", mason=0),
        "ronin": dict(build=(RONIN,), opening="Silver", mason=0),
        "envoy": dict(build=(ENVOY,), opening="Silver", mason=0),
        "butcher": dict(build=(BUTCHER, BUTCHER), opening="Silver", mason=0),
        "gold mine": dict(build=(BOAT, BUTCHER, PLAZA, BUTCHER), three=BOAT, mine="always"),
        "riverboat": dict(build=core, three=BOAT, mine="never"),
        "selective": dict(build=core, three=BOAT),
        "pair": dict(build=(SOOTH, BUTCHER), opening="Silver", mason=0),
        "core": dict(build=core),
        "silver": dict(build=core, opening="Silver"),
        "first butcher": dict(
            build=(BUTCHER, SOOTH, PLAZA, BUTCHER, SOOTH, PLAZA), upgrade="build"
        ),
        "shrine": dict(
            build=(SOOTH, SHRINE, BUTCHER, PLAZA, SOOTH, PLAZA, BUTCHER), opening=SHRINE
        ),
        "poet": dict(build=(SOOTH, POET, BUTCHER, PLAZA, POET, SOOTH, PLAZA), opening=POET),
        "thin": dict(
            build=(SHRINE, SOOTH, PLAZA, BUTCHER, PLAZA, SOOTH, BUTCHER),
            opening=SHRINE,
            keep=1,
            mason=6,
        ),
        "rush": dict(
            build=(POET, SOOTH, POET, BUTCHER, PLAZA, SOOTH, PLAZA), opening=POET, mason=6
        ),
        "broker": dict(
            build=(SOOTH, BROKER, BUTCHER, PLAZA, SOOTH, BUTCHER), two="Stonemason", mason=6
        ),
        "draw": dict(
            build=(SOOTH, ENVOY, PLAZA, BUTCHER, PLAZA, SOOTH, PLAZA, BUTCHER), green=8, mason=6
        ),
        "shadow": dict(build=(SOOTH, PLAZA, RONIN, BUTCHER, PLAZA, SOOTH, BUTCHER), mason=6),
        "builder": dict(build=core, upgrade="build", mason=6),
        "continue": dict(build=core, rescue=True, mason=6, upgrade="early"),
        "no mason": dict(build=core, mason=0),
        "early": dict(build=core, upgrade="early", mason=6),
        "coffers": dict(build=core, upgrade="never"),
    }


def refinements():
    builds = {
        "shadow": (SOOTH, PLAZA, RONIN, BUTCHER, PLAZA, SOOTH, BUTCHER),
        "compact": (SOOTH, BUTCHER, PLAZA, RONIN),
        "twice": (SOOTH, SOOTH, PLAZA, BUTCHER, RONIN, PLAZA, BUTCHER),
        "lean": (SOOTH, BUTCHER, SOOTH, PLAZA, BUTCHER),
        "heavy": (SOOTH, BUTCHER, PLAZA, BUTCHER, PLAZA, BUTCHER, SOOTH, RONIN),
        "shrine": (SOOTH, SHRINE, BUTCHER, PLAZA, RONIN, SOOTH, PLAZA, BUTCHER),
        "rush": (SOOTH, POET, SOOTH, BUTCHER, PLAZA, BUTCHER),
        "broker": (SOOTH, BROKER, PLAZA, BUTCHER, SOOTH, RONIN, PLAZA),
        "draw": (SOOTH, PLAZA, BUTCHER, ENVOY, PLAZA, SOOTH, BUTCHER),
        "villages": (SOOTH, PLAZA, BUTCHER, PLAZA, RONIN, PLAZA, SOOTH, PLAZA, BUTCHER),
        "butcher": (BUTCHER, SOOTH, PLAZA, RONIN, BUTCHER, SOOTH, PLAZA),
        "boat": (SOOTH, BOAT, PLAZA, BUTCHER, SOOTH, BUTCHER, PLAZA),
    }
    options = {}
    for name, build in builds.items():
        opening = dict(shrine=SHRINE, rush=POET).get(name, PLAZA)
        for i, variant in enumerate(
            [
                dict(opening=opening, mason=0, attack=False),
                dict(opening="Silver", mason=7, upgrade="early", finish=2),
                dict(opening=opening, mason=6, upgrade="estate", finish=1, silvers=2),
                dict(opening=opening, mason=7, gold=3, finish=2, duchy=5, estate=3),
                dict(opening="Silver", mason=0, gold=5, duchy=3, attack=False),
                dict(opening=opening, mason=6, silvers=5, upgrade="early", finish=2),
            ]
        ):
            options[f"{name}-{i}"] = dict(build=build, **variant)
    return options


def challenge():
    """Vary Soothsayer, Ronin, village support, Silver caps and point timing together."""
    options = {}
    for name, build in {
        "double": (SOOTH, SOOTH, PLAZA, BUTCHER, RONIN, PLAZA, BUTCHER),
        "fast": (SOOTH, SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
        "rush": (SOOTH, SOOTH, RONIN),
        "money": (SOOTH, RONIN),
        "draw": (SOOTH, RONIN, PLAZA, BUTCHER, PLAZA, SOOTH, BUTCHER),
        "single": (SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
        "shadows": (SOOTH, RONIN, PLAZA, RONIN, PLAZA, BUTCHER, SOOTH),
        "second": (SOOTH, RONIN, PLAZA, SOOTH, BUTCHER, PLAZA, BUTCHER),
        "gold": (SOOTH, RONIN, PLAZA, SOOTH, PLAZA, SOOTH),
        "three": (SOOTH, SOOTH, SOOTH, RONIN, PLAZA, PLAZA, BUTCHER),
        "shrine": (SOOTH, SHRINE, RONIN, SOOTH, PLAZA, BUTCHER, PLAZA),
        "poet": (SOOTH, POET, SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
    }.items():
        opening = dict(shrine=SHRINE, poet=POET).get(name, PLAZA if PLAZA in build else "Silver")
        for i, variant in enumerate(
            [
                dict(opening=opening, attack=False),
                dict(opening="Silver", silvers=4, finish=1),
                dict(opening=opening, silvers=5, finish=2, duchy=5, estate=3),
                dict(opening=opening, silvers=2, finish=1, gold=2, attack=False),
                dict(opening="Silver", silvers=5, duchy=3, attack=False),
                dict(opening=opening, silvers=4, finish=1, mason=7, duchy=5),
            ]
        ):
            options[f"{name}-{i}"] = dict(build=build, **{"mason": 0, **variant})
    return options


def tactics():
    options = {}
    for name, build in {
        "compact": (SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
        "draw": (SOOTH, RONIN, PLAZA, RONIN, PLAZA, BUTCHER, SOOTH),
        "shrine": (SOOTH, SHRINE, RONIN, SOOTH, PLAZA, BUTCHER, PLAZA),
        "thin": (SOOTH, SHRINE, RONIN, PLAZA, BUTCHER, PLAZA),
        "attack": (SOOTH, SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
        "silver": (SOOTH, RONIN, PLAZA, BUTCHER, PLAZA),
    }.items():
        opening = {"shrine": SHRINE, "thin": SHRINE, "silver": "Silver"}.get(name, PLAZA)
        for i, changes in enumerate(
            [
                dict(),
                dict(order="race"),
                dict(order="sooth"),
                dict(order="race", silvers=7, duchy=4),
                dict(order="sooth", finish=1, estate=2, attack=False),
                dict(order="sooth", finish=0, duchy=4, silvers=3),
                dict(order="sooth", finish=2, duchy=6, silvers=6),
                dict(order="race", finish=1, duchy=5, silvers=4, estate=2, attack=False),
            ]
        ):
            base = dict(
                build=build, opening=opening, silvers=5, finish=2, duchy=5, estate=3, mason=0
            )
            options[f"{name}-{i}"] = {**base, **changes}
    return options


def deal(pair, seed, seat):
    random.seed(seed)

    def strategy(cfg):
        if isinstance(cfg, RiverboatPanic):
            return cfg
        return RiverboatPanic(**cfg) if cfg is not None else create_big_money_late_points()

    ais = [GeneticAI(strategy(cfg)) for cfg in pair]
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.initialize_game(
        ais[::-1] if seat else ais,
        [get_card(n) for n in BOARD.kingdom_cards],
        events=[get_event(n) for n in BOARD.events],
        prophecy=get_prophecy(BOARD.prophecy),
        riverboat_set_aside=get_card(BOARD.riverboat),
    )
    return state, ais


def game(pair, seed, seat, trace=False):
    state, ais = deal(pair, seed, seat)
    stats = Counter()
    opening = sum(c.stats.coins for c in state.players[seat].hand)
    while not state.is_game_over():
        player = state.current_player
        cleanup = state.phase == "cleanup"
        if cleanup:
            if trace:
                print(
                    ais.index(player.ai),
                    player.turns_taken,
                    state.sun_tokens,
                    player.coin_tokens,
                    [c.name for c in player.in_play],
                    player.bought_this_turn,
                    player.gained_cards_this_turn,
                )
            if player.ai is ais[0]:
                gains = player.gained_cards_this_turn
                stats["reached"] |= int("Province" in gains)
                for card in player.in_play:
                    if card.name in (ENVOY, BROKER):
                        stats[f"played {card.name}"] += 1
                stats["province_buys"] += player.bought_this_turn.count("Province")
                stats["doubles"] += gains.count("Province") >= 2
                stats["continue"] += "Continue" in player.bought_this_turn
                if "Province" in gains and not stats["first"]:
                    stats["first"] = player.turns_taken
        state.play_turn()
        if cleanup and player.ai is ais[0]:
            # River Shrine can gain a Plaza during cleanup itself.
            stats.update(player.gained_cards_last_turn)
    outcome = GameOutcome.from_state(state)
    stats["panic"] = int(state.prophecy.is_active)
    stats["opening_5_2"] = int(opening in (2, 5))
    stats["opening_5_2_share"] = outcome.win_share(seat) * stats["opening_5_2"]
    stats["turns"] = outcome.turns_taken[seat]
    stats["score"] = outcome.scores[seat]
    stats["margin"] = outcome.scores[seat] - outcome.scores[1 - seat]
    stats[outcome.result_for(seat)] += 1
    stats["piles"] = outcome.termination_reason == "three_piles_depleted"
    return outcome.win_share(seat), stats


def block(args):
    pair, seeds = args
    stats = Counter()
    shares = []
    for seed in seeds:
        points = 0
        for seat in (0, 1):
            share, details = game(pair, seed, seat)
            points += share
            stats.update(details)
        shares.append(points / 2)
    return shares, stats


def matches(pool, candidates, opponents, first, pairs, *, seeds=None):
    if seeds is None:
        seeds = range(first, first + pairs)
    jobs = []
    for name, a in candidates.items():
        for opponent, b in opponents.items():
            jobs.append(
                (
                    name,
                    opponent,
                    [pool.submit(block, ((a, b), seeds[i : i + 8])) for i in range(0, pairs, 8)],
                )
            )
    for name, opponent, work in jobs:
        shares, stats = [], Counter()
        for future in work:
            scores, details = future.result()
            shares.extend(scores)
            stats.update(details)
        yield name, opponent, shares, stats


def screen(pool, options, rivals, first, pairs):
    rows = {name: {} for name in options}
    for name, opp, shares, stats in matches(pool, options, rivals, first, pairs):
        rows[name][opp] = [fmean(shares), stats["truncated"], stats["margin"] / (pairs * 2)]
    rank = sorted(rows, key=lambda name: -fmean(v[0] for v in rows[name].values()))
    for name in rank:
        data = rows[name].values()
        print(
            name,
            round(fmean(v[0] for v in data), 4),
            [round(v[0], 3) for v in data],
            sum(v[1] for v in data),
            round(fmean(v[2] for v in data), 2),
            flush=True,
        )
    return rank


FINALISTS = ("thin-0", "thin-5", "thin-3", "thin-4", "silver-4", "draw-4", "shrine-4", "compact-4")


def finalists():
    candidates = tactics()
    return {n: candidates[n] for n in FINALISTS}


def playoff(pool, pairs):
    """All unordered pairs play the same fresh seeds in both seat orders."""
    field = finalists()
    results = {name: Counter() for name in field}
    for i, name in enumerate(field):
        other = {opp: field[opp] for opp in list(field)[i + 1 :]}
        for a, b, shares, stats in matches(pool, {name: field[name]}, other, 45000, pairs):
            for who, share, margin in [
                (a, fmean(shares), stats["margin"]),
                (b, 1 - fmean(shares) - stats["truncated"] / (pairs * 2), -stats["margin"]),
            ]:
                results[who].update(share=share, margin=margin, caps=stats["truncated"])
    rank = sorted(
        results, key=lambda n: (results[n]["caps"], -results[n]["share"], -results[n]["margin"])
    )
    for n in rank:
        print(n, results[n]["share"] / (len(field) - 1), results[n]["caps"], results[n]["margin"])


def panic_options():
    options = {}
    for name in ("shrine-4", "thin-0", "thin-5", "thin-4"):
        base = finalists()[name]
        for i, changes in enumerate(
            [
                dict(),
                dict(pass_shrine=True),
                dict(pass_shrine=True, keep=6, copper=2, shrine_gain="silver"),
                dict(pass_shrine=True, keep=5, copper=1),
                dict(pass_shrine=True, keep=3, copper=0, shrine_gain="silver"),
                dict(pass_shrine=True, keep=3, copper=0),
                dict(pass_shrine=True, keep=6, copper=5, estate=3),
                dict(pass_shrine=True, keep=4, copper=2, estate=3, duchy=4),
                dict(pass_shrine=True, keep=4, copper=4, conserve=False),
                dict(pass_shrine=True, keep=7, copper=7),
            ]
        ):
            options[f"{name}/{i}"] = {**base, **changes}
    return options


def validate(pool, pairs, *, split=False):
    from dominion.analysis.seed_stats import t_interval
    from dominion.strategy.strategies.riverboat_panic import create_soothsayer_ronin

    selected = create_soothsayer_ronin().strategy_parameters()
    original = plans()
    rivals = {
        "runner up": panic_options()["thin-0/7"],
        "playoff winner": finalists()["shrine-4"],
        "buy through shrine": dict(selected, pass_shrine=False),
        "stonemason at seven": dict(selected, mason=7),
        "plaza": finalists()["compact-4"],
        "double ronin": finalists()["draw-4"],
        "two soothsayers": refinements()["twice-0"],
        "poet": original["rush"],
        "envoy engine": original["draw"],
        "broker": original["broker"],
        "soothsayer money": original["sooth"],
        "big money": original["money"],
        "riverboat always": dict(selected, three=BOAT, mine="always"),
        "riverboat never": dict(selected, three=BOAT, mine="never"),
        "riverboat selective": dict(selected, three=BOAT, mine="early"),
        "skip ronin": dict(selected, build=tuple(n for n in selected["build"] if n != RONIN)),
        "skip butcher": dict(selected, build=tuple(n for n in selected["build"] if n != BUTCHER)),
        "skip shrine": dict(
            selected, opening=PLAZA, build=tuple(n for n in selected["build"] if n != SHRINE)
        ),
        "skip continue": dict(selected, finish=0),
    }
    first = 60000 if split else 51000
    seeds = None
    if split:
        # Identical start type for both players, with real shuffles in either order.
        seeds = []
        seed = first
        while len(seeds) < pairs:
            state, _ = deal((selected, selected), seed, 0)
            if all(sum(c.stats.coins for c in p.hand) in (2, 5) for p in state.players):
                seeds.append(seed)
            seed += 1
        rivals = {"add stonemason": dict(selected, two="Stonemason")}
        for name in (SHRINE, RONIN, BUTCHER):
            order = list(selected["build"])
            order.remove(name)
            rivals[name] = dict(selected, build=(name, *order))

    results = {}
    for _, name, shares, stats in matches(
        pool, {"selected": selected}, rivals, first, pairs, seeds=seeds
    ):
        low, high = t_interval(shares)
        results[name] = dict(
            opponent=rivals[name],
            share=fmean(shares),
            interval=[max(0, low), min(1, high)],
            stats=stats,
        )
        print(
            name,
            round(fmean(shares), 4),
            [round(float(low), 4), round(float(high), 4)],
            stats["truncated"],
            flush=True,
        )
    return dict(
        selected=selected,
        first_seed=first,
        pairs=pairs,
        matches=results,
        **({"seeds": seeds} if split else {}),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--pairs", type=int, default=32)
    parser.add_argument(
        "--stage",
        choices=(
            "screen",
            "refine",
            "challenge",
            "tactics",
            "playoff",
            "panic",
            "validate",
            "split",
        ),
        default="screen",
    )
    parser.add_argument("--output", type=Path, help="Save validation settings and results as JSON.")
    args = parser.parse_args()
    if not 1 <= args.pairs <= 1000:
        parser.error("Use 1 to 1000 pairs so the stage seed ranges stay separate.")
    options = plans()
    with ProcessPoolExecutor(args.workers) as pool:
        if args.stage in ("validate", "split"):
            data = validate(pool, args.pairs, split=args.stage == "split")
            if args.output:
                args.output.write_text(json.dumps(data, indent=2) + "\n")
            return
        if args.stage == "panic":
            pool_set = finalists()
            return screen(
                pool,
                panic_options(),
                {n: pool_set[n] for n in ("shrine-4", "thin-0", "compact-4")},
                46000,
                args.pairs,
            )
        if args.stage == "playoff":
            return playoff(pool, args.pairs)
        if args.stage == "tactics":
            pool_set = challenge()
            return screen(
                pool,
                tactics(),
                {n: pool_set[n] for n in ("single-2", "shadows-4", "shrine-0")},
                44000,
                args.pairs,
            )
        if args.stage == "challenge":
            pool_set = refinements()
            return screen(
                pool,
                challenge(),
                {n: pool_set[n] for n in ("twice-0", "shadow-1", "shrine-0")},
                43000,
                args.pairs,
            )
        if args.stage == "refine":
            return screen(
                pool,
                refinements(),
                {n: options[n] for n in ("shadow", "shrine", "silver")},
                42000,
                args.pairs,
            )
        screen(
            pool, options, {n: options[n] for n in ("core", "shrine", "sooth")}, 41000, args.pairs
        )


if __name__ == "__main__":
    main()
