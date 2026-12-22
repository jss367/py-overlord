"""Replay the Sentry engine and controlled variants against the earlier recommendation."""

import argparse
from collections import Counter
import json
import random

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.analysis.challengers import _butcher_plans, _kingdom
from dominion.analysis.seed_stats import t_interval
from dominion.boards.loader import load_board
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.strategies.sentry_artisan import SentryArtisan, create_sentry_artisan


def previous_player(board):
    """Recover the exact Butcher and Smithy policy from the earlier search."""
    plans = _butcher_plans(board, _kingdom(board, classic=False), refine=True)
    label = "1 Butcher after Gold then 1 Smithy. Upgrade Gold at 6 Provinces left, Silver at 5."
    return next(plan.player for plan in plans if plan.label == label)


def variants():
    return {
        "Full engine": SentryArtisan(),
        "No Sentry": SentryArtisan(sentries=0),
        "No Throne Room": SentryArtisan(thrones=0),
        "One Throne Room": SentryArtisan(thrones=1),
        "Three Throne Rooms": SentryArtisan(thrones=3),
        "No Candlestick Maker": SentryArtisan(candles=0),
        "One Artisan": SentryArtisan(artisans=1),
        "One Artisan without Throne Room": SentryArtisan(artisans=1, thrones=0),
        "Two Artisans": SentryArtisan(artisans=2),
        "Gain Duchy at five Provinces": SentryArtisan(gain_provinces=5),
        "One Smithy instead of Artisan": SentryArtisan(artisans=0, smithies=1),
        "Smithy with earlier scoring": SentryArtisan(
            artisans=0, smithies=1, thrones=1, score_labs=1,
            score_provinces=6, gold_below=16, silver_below=16,
        ),
    }


def report(label, result, reference=None):
    row = {"player": label, **verdict(result)}
    if reference is not None:
        differences = [a - b for a, b in zip(result.shares, reference.shares, strict=True)]
        row["change_vs_full"] = result.share - reference.share
        row["change_interval"] = t_interval(differences)
    print(json.dumps(row), flush=True)


class ObservedEngine(GeneticAI):
    """Count decisions without changing the player's action or gain choices."""

    def __init__(self):
        super().__init__(create_sentry_artisan())
        self.tally = Counter()

    def choose_action(self, state, choices):
        card = super().choose_action(state, choices)
        if getattr(state, "_choosing_main_action_phase", False):
            if card and card.name == "Throne Room":
                stage = "2+ Labs" if state.current_player.count("Laboratory") >= 2 else "0–1 Labs"
                self.tally[f"Throne Room plays with {stage}"] += 1
                if not any(c and c.name != "Throne Room" for c in choices):
                    self.tally[f"No other Action type with {stage}"] += 1
        elif card:
            # Throne Room is the only source of nested Action choices in this deck.
            self.tally[f"Doubled {card.name}"] += 1
        return card

    def choose_free_gain(self, state, player, choices, context):
        card = super().choose_free_gain(state, player, choices, context)
        if context.source == "Artisan" and card:
            self.tally[f"Artisan gained {card.name}"] += 1
        return card


def observe(battle, old, pairs):
    counts = Counter()
    for seed in range(125000000, 125000000 + pairs):
        for seat in (0, 1):
            random.seed(seed)
            engine = ObservedEngine()
            seats = [GeneticAI(old)]
            seats.insert(seat, engine)
            game = battle.run_game(*seats, battle.kingdom_cards)
            counts["games"] += 1
            counts["capped"] += game.outcome.truncated
            counts.update(engine.tally)
    print(json.dumps(counts, sort_keys=True))


def screen(battle, old):
    """Replay the last development screen, before locking the validation player."""
    candidates = {}
    for artisans in (1, 2, 3, 4):
        for labs, provinces, gain_labs, gain_provinces in ((7, 4, 9, 1), (8, 2, 10, 1), (5, 4, 7, 3)):
            for thrones in (0, 1, 2, 3):
                name = (
                    f"{artisans} Artisans, {thrones} Throne Rooms, "
                    f"buy at {labs} Labs or {provinces} Provinces, "
                    f"gain at {gain_labs} Labs or {gain_provinces} Provinces"
                )
                candidates[name] = SentryArtisan(
                    artisans=artisans, thrones=thrones, score_labs=labs,
                    score_provinces=provinces, gain_labs=gain_labs, gain_provinces=gain_provinces,
                )
    matches = play_matches(
        battle, [(player, old) for player in candidates.values()], first_seed=97000000, pairs=96,
    )
    for name, match in zip(candidates, matches, strict=True):
        report(name, match)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--pairs", type=int, default=1000, help="Shuffle pairs per variant")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observe", action="store_true", help="Count plays and Artisan gains")
    mode.add_argument("--screen", action="store_true", help="Replay 48 development candidates")
    mode.add_argument("--adaptive", action="store_true", help="Test the response to a split pile")
    mode.add_argument("--contested", action="store_true", help="Compare players sharing the engine")
    args = parser.parse_args()
    board = load_board("boards/butcher_sentry.txt")
    old = previous_player(board)
    players = variants()
    full = players["Full engine"]
    with StrategyBattle(board_config=board, workers=args.workers, log_frequency=0) as battle:
        if args.screen:
            screen(battle, old)
            return
        if args.adaptive:
            adaptive = create_sentry_artisan()
            rivals = {
                "three Artisans and two Throne Rooms": full,
                "one Artisan and two Throne Rooms": players["One Artisan"],
                "one Artisan and one Throne Room": SentryArtisan(artisans=1, thrones=1),
                "the search challenger": SentryArtisan(
                    artisans=1, thrones=1, score_labs=6, score_provinces=5,
                    estates=2, throne_at=3,
                ),
            }
            matches = play_matches(
                battle, [(adaptive, rival) for rival in rivals.values()],
                first_seed=127000000, pairs=args.pairs,
            )
            for name, match in zip(rivals, matches, strict=True):
                report(f"Adaptive vs. {name}", match)
            return
        if args.contested:
            # When both players rush the same piles the best balance can change.
            rivals = ["One Artisan", "Three Throne Rooms", "No Candlestick Maker"]
            matches = play_matches(
                battle, [(full, players[name]) for name in rivals],
                first_seed=124000000, pairs=args.pairs,
            )
            for name, match in zip(rivals, matches, strict=True):
                report(f"Full engine vs. {name}", match)
            return
        if args.observe:
            observe(battle, old, args.pairs)
            return
        full = create_sentry_artisan()
        for seed in (121000000, 122000000):
            result, = play_matches(battle, [(full, old)], first_seed=seed, pairs=2 * args.pairs)
            report(f"Full engine vs. Butcher and Smithy, seed {seed}", result)

        matches = play_matches(
            battle, [(player, old) for player in players.values()],
            first_seed=123000000, pairs=args.pairs,
        )
        for name, match in zip(players, matches, strict=True):
            report(name, match, matches[0])


if __name__ == "__main__":
    main()
