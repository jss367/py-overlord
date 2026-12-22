"""Count actual buys and gains in paired games on the Butcher and Sentry board."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from runpy import run_path
from statistics import fmean
import json
import random

import cloudpickle

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.challenge_matches import Match, verdict
from dominion.analysis.seed_stats import t_interval
from dominion.boards.loader import load_board
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.strategies.sentry_artisan import (
    SentryArtisan,
    create_sentry_artisan,
)
from dominion.strategy.strategies.sentry_artisan_butcher import (
    SentryArtisanButcher,
    create_sentry_artisan_butcher,
)
from scripts.compare_sentry_artisan import previous_player


BOARD = "boards/butcher_sentry.txt"


class EarlierMaker(SentryArtisan):
    """Move Maker ahead of the third Silver, or use Artisan for the first one."""

    def __init__(self, *, gain=False, build=False, **kwargs):
        super().__init__(adapt_to_split=True, **kwargs)
        self.gain = gain
        self.build = build

    def choose_free_gain(self, state, player, choices, context):
        counts = context.owned_counts
        if (
            self.gain
            and context.source == "Artisan"
            and counts.get("Laboratory", 0) >= 2
            and not counts.get("Candlestick Maker")
            and state.supply["Province"] > 2
        ):
            maker = self._pick(choices, ["Candlestick Maker"])
            if maker:
                return maker
        return super().choose_free_gain(state, player, choices, context)

    def choose_gain(self, state, player, choices):
        normal = super().choose_gain(state, player, choices)
        if self.build:
            if (
                player.buys >= 2 and player.coins + player.coin_tokens >= 16
            ) or "Province" in player.bought_this_turn:
                return self._pick(choices, ["Province"]) or normal
            income = sum(c.stats.coins for c in player.all_cards() if c.is_treasure)
            if (
                normal
                and income < 16
                and state.supply["Province"] > 3
                and (
                    normal.name == "Province"
                    or (
                        normal.name == "Laboratory"
                        and player.count("Laboratory") >= 2
                        and player.count("Artisan")
                    )
                )
            ):
                return self._pick(choices, ["Gold"]) or normal
        if (
            not self.gain
            and normal
            and normal.name == "Silver"
            and player.count("Silver") >= 2
            and player.count("Candlestick Maker") < self.candles
        ):
            return self._pick(choices, ["Candlestick Maker"]) or normal
        return normal


class ButcherControl(SentryArtisanButcher):
    """Vary Butcher timing and what we do with its Coffers."""

    def __init__(
        self, *, early=False, copper=False, upgrade=True, always=False, buy_maker=True
    ):
        super().__init__(candles=int(buy_maker and not early))
        self.early = early
        self.copper = copper
        self.upgrade = upgrade
        self.always = always

    def _want_butcher(self, state, counts):
        if self.always:
            return (
                not state.supply["Laboratory"]
                and state.supply["Province"] > 1
                and not counts.get("Butcher")
            )
        return not self.early and super()._want_butcher(state, counts)

    def choose_gain(self, state, player, choices):
        normal = super().choose_gain(state, player, choices)
        if (
            self.early
            and player.count("Laboratory")
            and not player.count("Butcher")
            and state.supply["Province"] > 2
            and not (normal and normal.is_victory)
        ):
            return self._pick(choices, ["Butcher"]) or normal
        return normal

    def choose_trash(self, state, player, choices):
        if (
            self.copper
            and not player.count("Candlestick Maker")
            and state.supply["Candlestick Maker"]
            and player.coin_tokens >= 2
        ):
            copper = self._pick(choices, ["Copper"])
            if copper:
                return copper
        return super().choose_trash(state, player, choices) if self.upgrade else None

    def choose_free_gain(self, state, player, choices, context):
        if context.source == "Butcher" and context.sacrificed.name == "Copper":
            return self._pick(choices, ["Candlestick Maker"])
        return super().choose_free_gain(state, player, choices, context)


def panels():
    guide = create_sentry_artisan()
    late = create_sentry_artisan_butcher()
    money = previous_player(load_board(BOARD))
    search = SentryArtisan(
        adapt_to_split=True,
        artisans=2,
        score_labs=6,
        gain_labs=8,
        duchies=4,
        keep_estates=5,
        throne_at=5,
    )
    return [
        (
            "guide",
            guide,
            550000000,
            800,
            {
                "original": guide,
                "late_butcher": late,
                "no_maker": SentryArtisan(adapt_to_split=True, candles=0),
                "earlier_maker": EarlierMaker(),
                "two_makers": EarlierMaker(candles=2),
                "artisan_maker": EarlierMaker(gain=True),
                "save_for_16": EarlierMaker(build=True),
                "early_copper_to_maker": ButcherControl(
                    early=True, copper=True, upgrade=False
                ),
                "early_copper_then_upgrades": ButcherControl(early=True, copper=True),
                "late_coffers_only": ButcherControl(upgrade=False),
                "late_copper_to_maker": ButcherControl(copper=True, upgrade=False),
                "late_copper_then_upgrades": ButcherControl(copper=True),
                "late_without_maker": SentryArtisanButcher(candles=0),
            },
        ),
        ("replication", guide, 551000000, 2000, {"late_butcher": late}),
        (
            "money",
            money,
            552000000,
            800,
            {
                "original": guide,
                "late_butcher": late,
                "unconditional": ButcherControl(always=True),
            },
        ),
        ("search", search, 553000000, 800, {"original": guide, "late_butcher": late}),
        # Follow-up after seeing the no-Maker result against the original guide.
        (
            "maker_duel",
            late,
            554000000,
            2000,
            {
                "late_without_maker": SentryArtisanButcher(candles=0),
                "late_copper_instead_of_buying": ButcherControl(
                    copper=True, buy_maker=False
                ),
                "late_copper_then_upgrades": ButcherControl(copper=True),
            },
        ),
        (
            "maker_money",
            money,
            555000000,
            800,
            {
                "late_butcher": late,
                "late_without_maker": SentryArtisanButcher(candles=0),
                "earlier_maker": EarlierMaker(),
                "two_makers": EarlierMaker(candles=2),
                "save_for_16": EarlierMaker(build=True),
                "early_copper_then_upgrades": ButcherControl(early=True, copper=True),
            },
        ),
    ]


class Observed(GeneticAI):
    """Keep the real transaction lists, including purchases after the first."""

    def __init__(self, strategy):
        super().__init__(strategy)
        self.turns = {}
        self.upgrades = Counter()

    def choose_buy(self, state, choices):
        me = state.current_player
        # Each turn gets fresh lists. The losing-buy guard can re-ask or
        # simulate on a clone, so never count a proposed buy as a purchase.
        self.turns.setdefault(
            me.turns_taken,
            (
                me.buys,
                me.coins + me.coin_tokens,
                state.supply["Province"],
                me.bought_this_turn,
                me.gained_cards_this_turn,
            ),
        )
        return super().choose_buy(state, choices)

    def choose_free_gain(self, state, player, choices, context):
        card = super().choose_free_gain(state, player, choices, context)
        if context.source == "Butcher" and context.sacrificed and card:
            self.upgrades[f"{context.sacrificed.name} to {card.name}"] += 1
        return card

    def metrics(self):
        totals = Counter(self.upgrades, turns=len(self.turns))
        for buys, cash, left, bought, gained in self.turns.values():
            totals["extra_buy_turns"] += buys >= 2
            totals["used_extra_turns"] += len(bought) >= 2
            totals["money_only_turns"] += cash >= 16 and buys == 1 and left >= 2
            totals["ready_turns"] += cash >= 16 and buys >= 2 and left >= 2
            totals["maker_gains"] += gained.count("Candlestick Maker")
            totals["butcher_gains"] += gained.count("Butcher")
            totals["province_buys"] += bought.count("Province")
            totals["province_gains"] += gained.count("Province")
            totals["double_buy_turns"] += bought.count("Province") >= 2
            totals["double_gain_turns"] += gained.count("Province") >= 2
            totals["upgrade_and_buy_turns"] += (
                gained.count("Province") > bought.count("Province") >= 1
            )
            totals["duchies"] += gained.count("Duchy")
        return totals


def _chunk(job):
    players, seeds = job
    left, right = cloudpickle.loads(players)
    shares, totals = [], Counter()
    with StrategyBattle(board_config=load_board(BOARD), log_frequency=0) as battle:
        for seed in seeds:
            scores = []
            for seat in (0, 1):
                random.seed(seed)
                me = Observed(deepcopy(left))
                other = GeneticAI(deepcopy(right))
                seats = (me, other) if seat == 0 else (other, me)
                game = battle.run_game(*seats, battle.kingdom_cards)
                if game.outcome.truncated:
                    raise ValueError(f"Unfinished game at seed {seed}, seat {seat}")
                if len(me.turns) != game.outcome.turns_taken[seat]:
                    raise ValueError(f"Missed a turn at seed {seed}, seat {seat}")
                scores.append(game.win_share(me))
                totals["margin"] += (
                    game.outcome.scores[seat] - game.outcome.scores[1 - seat]
                )
                totals["ties"] += game.result_for(me) == "tie"
                stats = me.metrics()
                totals.update(stats)
                totals.update(
                    {key + "_games": int(value > 0) for key, value in stats.items()}
                )
            shares.append(fmean(scores))
    return shares, totals


def compare(pool, opponent, seed, pairs, players):
    chunks = [range(i, min(i + 8, seed + pairs)) for i in range(seed, seed + pairs, 8)]
    payloads = [cloudpickle.dumps((p, opponent)) for p in players.values()]
    results = pool.map(
        _chunk, ((payload, part) for payload in payloads for part in chunks)
    )
    rows, matches = {}, {}
    for label in players:
        scores, totals = [], Counter()
        for _ in chunks:
            shares, stats = next(results)
            scores.extend(shares)
            totals.update(stats)
        match = Match(
            tuple(scores), totals.pop("margin") / (2 * pairs), totals.pop("ties"), 0
        )
        matches[label] = match
        rows[label] = dict(**verdict(match), counts=totals)
    for label, row in rows.items():
        for key in ("original", "late_butcher"):
            if key in matches and label != key:
                diffs = [
                    a - b
                    for a, b in zip(
                        matches[label].shares, matches[key].shares, strict=True
                    )
                ]
                row["vs_" + key] = dict(change=fmean(diffs), interval=t_interval(diffs))
    return dict(first_seed=seed, pairs=pairs, players=rows)


def replay_search(pool, directory):
    """Audit both saved recommendations after an equal-budget blind search."""
    benchmark = json.loads((directory / "summary.json").read_text())
    (row,) = benchmark["results"]
    if row["board"] != Path(BOARD).stem or "scoring_vs_draw" not in row:
        raise ValueError(
            "Expected --compare-scoring results for the Butcher and Sentry board"
        )
    players = {
        key: run_path(str(directory / key / row["board"] / "strategy.py"))[
            "create_recommendation"
        ]()
        for key in ("draw", "scoring")
    }
    seed, pairs = row["first_seed"], benchmark["expert_pairs"]
    early = compare(pool, create_sentry_artisan(), seed, pairs, players)
    late = compare(pool, create_sentry_artisan_butcher(), seed, pairs, players)
    for method in players:
        original = row[method + "_vs_expert"]
        replayed = early["players"][method]
        if any(replayed[k] != v for k, v in original.items()):
            raise ValueError(f"Could not reproduce {method} in {directory}")
        row[method + "_vs_expert"] = replayed
        row[method + "_vs_upgrades"] = late["players"][method]
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--blind-results",
        type=Path,
        nargs="+",
        help="Replay local --compare-scoring output directories for this board",
    )
    args = parser.parse_args()
    report = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if args.blind_results:
            report["results"] = [
                replay_search(pool, path) for path in args.blind_results
            ]
        else:
            for panel, opponent, seed, pairs, players in panels():
                report[panel] = compare(pool, opponent, seed, pairs, players)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
