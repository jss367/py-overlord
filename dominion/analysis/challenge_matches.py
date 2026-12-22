"""Seeded two-seat matches for incumbent challenges."""

from dataclasses import dataclass
from statistics import fmean

import cloudpickle

from dominion.analysis.seed_stats import t_interval
from dominion.simulation.parallel_games import GameTask, chunk_games


@dataclass(frozen=True)
class Match:
    # Both seats of a shuffle are ONE observation for uncertainty estimates.
    shares: tuple[float, ...]
    margin: float
    ties: int
    capped: int

    @property
    def share(self):
        return fmean(self.shares)

    @property
    def opponent_share(self):
        """Both players get zero in a game that hits the turn limit."""
        return 1 - self.share - self.capped / (2 * len(self.shares))

    @property
    def rank(self):
        # Never select a line because of a giant score in a capped game.
        return (not self.capped, self.share, self.margin)

    def summary(self):
        return dict(
            games=2 * len(self.shares),
            win_share=self.share,
            mean_margin=self.margin,
            ties=self.ties,
            capped=self.capped,
        )


def verdict(match: Match):
    """Judge the direct matchup on fresh pairs after locking the challenger."""
    low, high = t_interval(match.shares)
    if match.capped:
        status = "incomplete"
    elif len(match.shares) < 100:
        status = "insufficient games"
    elif low > 0.5:
        status = "improved"
    elif high < 0.5:
        status = "worse"
    else:
        status = "inconclusive"
    return dict(**match.summary(), status=status, interval=[max(0, low), min(1, high)])


def compare_control(original: Match, challenger: Match):
    """Compare both players on the same seeds against a common opponent."""
    differences = [
        new - old for old, new in zip(original.shares, challenger.shares, strict=True)
    ]
    low, high = t_interval(differences)
    if original.capped or challenger.capped:
        status = "incomplete"
    elif high < 0:
        status = "regression"
    else:
        status = "no clear regression"
    return dict(
        original=original.summary(),
        challenger=challenger.summary(),
        difference_interval=[low, high],
        status=status,
    )


def play_matches(battle, matchups, *, first_seed, pairs):
    """Use common seeds within a stage and fresh strategy state every game."""
    if pairs < 1:
        raise ValueError("A match requires at least one pair")
    games = [(i, first_seed + i // 2) for i in range(2 * pairs)]
    chunks = chunk_games(games, 8)
    tasks = []
    for a, b in matchups:
        left, right = cloudpickle.dumps(a), cloudpickle.dumps(b)
        for chunk in chunks:
            tasks.append(
                GameTask(
                    len(tasks),
                    left,
                    right,
                    battle.kingdom_cards,
                    {},
                    chunk,
                    fresh_strategy_per_game=True,
                )
            )
    results = battle.get_pool().run(tasks)
    matches = []
    for start in range(0, len(tasks), len(chunks)):
        played = []
        for i in range(start, start + len(chunks)):
            result = results[i]
            if isinstance(result, BaseException):
                raise RuntimeError(f"Match worker failed on task {i}") from result
            played.extend(result.games)
        if [game.game_num for game in played] != list(range(2 * pairs)):
            raise RuntimeError("Missing or out-of-order games in a seat pair")
        matches.append(
            Match(
                shares=tuple(
                    (a.win_share + b.win_share) / 2
                    for a, b in zip(played[::2], played[1::2])
                ),
                margin=fmean(g.my_score - g.opp_score for g in played),
                ties=sum(g.result == "tie" for g in played),
                capped=sum(g.outcome.truncated for g in played),
            )
        )
    return matches
