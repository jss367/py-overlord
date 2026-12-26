"""Reusable, optional search hypotheses. Each builder makes fresh exportable policies."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.deck_plans import DeckPlan, compile_plan
from dominion.analysis.engine_archetypes import build_engine_seeds
from dominion.boards.loader import BoardConfig
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule


# Increment when changing executable proposals so resumable batches stay comparable.
KNOWLEDGE_VERSION = 1


@dataclass(frozen=True)
class Hypothesis:
    card: str
    proposal: str
    confidence: Literal["Moderate", "Low"]
    evidence: str
    build: Callable[[BoardConfig], Iterator[EnhancedStrategy]]
    guide: str | None = None


def _partners(board, target):
    cards = kingdom_capabilities(board.kingdom_cards)
    return sorted(
        (
            c
            for c in cards.values()
            if c.is_action
            and c.name != target
            and not c.is_multiplier
            and (c.draw or c.coins or c.buys or c.is_attack)
        ),
        key=lambda c: (-c.draw - c.coins - c.buys - c.is_attack, c.name),
    )


def _city_quarter(board):
    # Prefer the dual-purpose engine that motivated the timing experiment.
    for _, engine in sorted(
        build_engine_seeds(board), key=lambda pair: pair[0] != "Engine City Quarter"
    ):
        if any(rule.card == "City Quarter" for rule in engine.gain_priority):
            yield engine
            break
    partners = _partners(board, "City Quarter")
    if partners:
        partner = partners[0].name
        yield compile_plan(
            board,
            DeckPlan(
                "Action density",
                (("City Quarter", 2), (partner, 4)),
                silver=5,
            ),
        )


def _delayed_quarter(board):
    others = sorted(
        c.name
        for c in kingdom_capabilities(board.kingdom_cards).values()
        if c.is_action and c.name != "City Quarter"
    )
    if not others:
        return
    for player in _city_quarter(board):
        for rule in player.gain_priority:
            if rule.card == "City Quarter":
                rule.condition = Rule.and_(Rule.has_cards(others, 2), rule.condition)
        yield player


def _chapel(board):
    partner = next((c for c in _partners(board, "Chapel") if c.draw >= 2), None)
    for floor in (3, 7):
        build = (("Chapel", 1),)
        if partner:
            build += ((partner.name, 2),)
        player = compile_plan(
            board,
            DeckPlan(
                "Early thinning",
                build,
                opening="Chapel",
                copper_floor=floor,
                silver=6,
            ),
        )
        # Reuse the plan's actual trash rules, including endgame and economy gates.
        useful = Rule.or_(
            *(
                Rule.and_(Rule.card_in_hand(r.card), r.condition)
                for r in player.trash_priority
            )
        )
        # After villages and cantrips, try useful thinning before terminal draw.
        if partner and not partner.actions:
            player.action_priority.sort(key=lambda r: r.card != "Chapel")
        for rule in player.action_priority:
            if rule.card == "Chapel":
                rule.condition = Rule.and_(useful, rule.condition)
        yield player


def _kings_court(board):
    for partner in _partners(board, "King's Court")[:2]:
        # A failed first purchase must not let a $7 hand skip the target requirement.
        player = compile_plan(
            board,
            DeckPlan(
                "Repeated actions",
                (("King's Court", 2), (partner.name, 4)),
                silver=5,
            ),
        )
        for rule in player.gain_priority:
            if rule.card == "King's Court":
                rule.condition = Rule.and_(
                    Rule.has_cards([partner.name], 2), rule.condition
                )
        yield player


def _peddler(board):
    partner = next(
        (c for c in _partners(board, "Peddler") if c.actions and c.draw), None
    )
    if partner:
        yield compile_plan(
            board,
            DeckPlan(
                "Action density",
                (("Peddler", 5), (partner.name, 5)),
                peddler_actions=3,
                silver=5,
            ),
        )


CARD_KNOWLEDGE = (
    Hypothesis(
        "City Quarter",
        "Wait for two other Action cards before buying City Quarter.",
        "Moderate",
        "Across 32 boards the score against omission rose from 5.8% to 38.8%. "
        "On 14 boards the delayed plan never bought it.",
        _delayed_quarter,
        "city-quarter-and-chapel.html",
    ),
    Hypothesis(
        "Chapel",
        "Play Chapel only when a card in hand meets the plan’s trash rules.",
        "Low",
        "Chapel removed nothing on 2,743 of 5,421 plays. The benefit of skipping "
        "those plays remains unproven.",
        _chapel,
        "city-quarter-and-chapel.html",
    ),
    Hypothesis(
        "King's Court",
        "Buy two copies of a promising Action before buying King’s Court.",
        "Low",
        "A multiplier needs a partner in hand. The two-copy threshold is untested.",
        _kings_court,
    ),
    Hypothesis(
        "Peddler",
        "Build with an Action that draws and provides Actions, then buy Peddler "
        "with at least three Actions in play.",
        "Low",
        "Three Actions reduce the printed $8 price to $2. The best timing is unproven.",
        _peddler,
    ),
)


def knowledge_candidates(board):
    """Offer alternatives without changing existing candidates or consuming search RNG."""
    for idea in CARD_KNOWLEDGE:
        if idea.card in board.kingdom_cards:
            for player in idea.build(board):
                player.description = f"{idea.proposal} {player.description}"
                yield idea.card, player
