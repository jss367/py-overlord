"""Compose deck plans from roles on the supplied kingdom. No strategy lookup."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from random import Random

from dominion.analysis.card_capabilities import CardCapabilities, kingdom_capabilities
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule


@dataclass(frozen=True)
class DeckPlan:
    family: str
    # In priority order. Purchases and gains can build different parts of the deck.
    build: tuple[tuple[str, int], ...]
    opening: str | None = None
    # A zero limit in the free gain list means take every available copy.
    gains: tuple[tuple[str, int], ...] = ()
    points: tuple[str, ...] = ()
    score_turn: int = 1
    gold_first: bool = False
    silver: int = 3
    copper_floor: int = 7
    peddler_actions: int = 0

    @property
    def label(self) -> str:
        targets = ", ".join(f"{n} {card}" for card, n in self.build)
        if self.copper_floor != 7:
            targets += f" (keep at least ${self.copper_floor} in Treasure)"
        if self.peddler_actions:
            targets += f" (Peddler after {self.peddler_actions}+ Actions in play)"
        opening = f"Open {self.opening}. " if self.opening else ""
        gain = ", ".join(f"{n} {card}" if n else card for card, n in self.gains)
        gain = f" Free gains in order: {gain}." if gain else ""
        if self.family == "Pile rush":
            return (
                f"{opening}Build {targets}, then rush {', '.join(self.points)}.{gain}"
            )
        priority = "after" if self.gold_first else "before"
        return (
            f"{opening}Build {targets} {priority} Gold, up to {self.silver} Silver. "
            f"Target Province from turn {self.score_turn}.{gain}"
        )

    def variants(self, rng: Random) -> Iterator["DeckPlan"]:
        """Adjust deck balance and timing together while preserving the engine."""
        for shift in (-1, 1):
            build = tuple(
                (name, max(1, n + rng.choice((shift, 0)))) for name, n in self.build
            )
            if self.family == "Pile rush":
                yield replace(self, build=build)
            else:
                yield replace(
                    self,
                    build=build,
                    score_turn=max(1, self.score_turn + 2 * shift),
                    silver=max(1, self.silver - shift),
                )
        if len(self.build) > 1:
            yield replace(self, opening=self.build[1][0])
        offset = 1 if self.gains and self.gains[0][0] == "Province" else 0
        if len(self.gains) >= offset + 2:
            a, b, *rest = self.gains[offset:]
            yield replace(self, gains=(*self.gains[:offset], b, a, *rest))


def _cap(card, copies):
    return Rule(card, Rule.max_in_deck(card, copies))


def _purchases(plan: DeckPlan, cards: dict[str, CardCapabilities]) -> list[Rule]:
    buys = []
    if plan.opening:
        buys.append(
            Rule(
                plan.opening,
                Rule.and_(
                    Rule.resources("turns_taken", "<=", 2),
                    Rule.max_in_deck(plan.opening, 1),
                ),
            )
        )
    scoring = Rule.or_(
        Rule.resources("turns_taken", ">=", plan.score_turn),
        Rule.provinces_left("<=", 4),
    )
    if "Colony" in cards:
        buys.append(Rule("Colony"))
        scoring = Rule.or_(scoring, Rule.colonies_left("<=", 2))
    buys.extend(
        [Rule("Province", scoring), Rule("Duchy", Rule.provinces_left("<=", 4))]
    )
    if "Platinum" in cards:
        buys.append(_cap("Platinum", 2))
    if plan.family == "Pile rush":
        buys.extend(_cap(*target) for target in plan.build)
        buys.extend(Rule(name) for name in plan.points)
        buys.extend(
            [
                Rule("Estate", Rule.empty_piles(">=", 1)),
                Rule("Silver"),
                Rule("Copper", Rule.has_cards(plan.points, 3)),
            ]
        )
    else:
        if plan.points:
            # While building, the first buy can add an expensive engine piece
            # even on turns when a gainer has already scored in the Action phase.
            spare = Rule.or_(
                scoring, Rule.resources("cards_gained_this_buy_phase", ">", 0)
            )
            buys.extend(Rule(name, spare) for name in plan.points if name != "Estate")
        else:
            buys.append(Rule("Estate", Rule.provinces_left("<=", 2)))
        if plan.gold_first:
            buys.append(Rule("Gold"))
        for name, count in plan.build:
            if name == "Peddler" and plan.peddler_actions:
                buys.append(
                    Rule(
                        name,
                        Rule.and_(
                            Rule.actions_in_play(">=", plan.peddler_actions),
                            Rule.max_in_deck(name, count),
                        ),
                    )
                )
            else:
                buys.append(_cap(name, count))
        for name in plan.points:
            if name == "Estate":
                bonus = next(
                    n for n, _ in plan.build if cards[n].scores_on_gain == "victory"
                )
                buys.append(
                    Rule(
                        name,
                        Rule.or_(
                            Rule.card_in_play(bonus), Rule.provinces_left("<=", 2)
                        ),
                    )
                )
            else:
                buys.append(Rule(name))
        if not plan.gold_first:
            buys.append(Rule("Gold"))
        buys.append(_cap("Silver", plan.silver))
    return buys


# Villages, scoring bonuses, cantrips, multipliers, draw, then terminal
# payloads. Discounts resolve before gainers check the live cost.
def _play_order(c: CardCapabilities) -> int:
    if c.actions >= 2:
        return 0
    if c.scores_on_gain:
        return 1
    if c.actions and get_card(c.name).is_victory:
        return 2
    if c.actions:
        return 3
    if c.is_multiplier:
        return 4
    if c.draw >= 2:
        return 5
    if c.discounts:
        return 6
    return 7


def compile_plan(board: BoardConfig, plan: DeckPlan) -> EnhancedStrategy:
    """Compile to ordinary, exportable rules, including the order of play."""
    cards = kingdom_capabilities(board.kingdom_cards)
    player = EnhancedStrategy()
    player.name = plan.family
    player.description = plan.label
    player.gain_priority = _purchases(plan, cards)
    if plan.gains:
        player.free_gain_priority = [
            Rule(name) if n == 0 else _cap(name, n) for name, n in plan.gains
        ]

    targets = dict.fromkeys(
        [*(n for n, _ in plan.build), *plan.points, *(n for n, _ in plan.gains)]
    )
    actions = [cards[n] for n in targets if n in cards and cards[n].is_action]

    for c in actions:
        if c.draws_per_victory:
            player.action_priority.append(
                Rule(c.name, Rule.resources("crossroads_played", "==", 0))
            )
    if (
        plan.family == "Repeated actions"
        or plan.family == "Draw engine"
        and not any(c.actions >= 2 for c in actions)
    ):
        # Double the draw card before it leaves the hand.
        actions.sort(key=lambda c: (not c.is_multiplier, _play_order(c)))
    else:
        actions.sort(key=_play_order)
    player.action_priority.extend(Rule(c.name) for c in actions)
    treasures = [n for n in targets if n in cards and cards[n].is_treasure]
    player.treasure_priority = [
        Rule(n)
        for n in (*treasures, "Platinum", "Gold", "Silver", "Copper")
        if n != "Platinum" or n in cards
    ]
    player.trash_priority = [
        Rule("Curse"),
        Rule("Estate", Rule.provinces_left(">", 3)),
        Rule("Copper", Rule.treasure_value_in_deck(">", plan.copper_floor)),
    ]
    return player


def _build(*slots):
    """Keep the first use of a multi-role card and omit unavailable slots."""
    targets = {}
    for card, copies in slots:
        if card is not None:
            targets.setdefault(card.name, copies)
    return tuple(targets.items())


def reachable(
    gainer: CardCapabilities, target: CardCapabilities, reduction: int
) -> bool:
    """Whether a coin-limited gain can reach the target at its setup price."""
    cost = get_card(target.name).cost
    return (
        not cost.debt
        and not cost.potions
        and target.cost - reduction <= gainer.gain_limit
    )


def deck_plans(board: BoardConfig) -> Iterator[DeckPlan]:
    """Work backward from ways of scoring to acquisition, draw and economy."""
    cards = sorted(
        (
            c
            for c in kingdom_capabilities(board.kingdom_cards).values()
            if c.name not in BASE_SUPPLY_CARDS
        ),
        key=lambda c: (c.cost, c.name),
    )
    gainers = [c for c in cards if c.gain_limit]
    victories = [c for c in cards if get_card(c.name).is_victory]
    village = next((c for c in cards if c.actions >= 2), None)
    draws = sorted(
        (c for c in cards if c.draw >= 2 and c.is_action),
        key=lambda c: (c.draw, c.actions, c.buys),
        reverse=True,
    )
    draw = next(iter(draws), None)
    buys = max(
        (c for c in cards if c.buys), key=lambda c: (c.actions, c.coins), default=None
    )
    discount = next((c for c in cards if c.discounts), None)
    reduction = board.card_cost_reduction

    for gainer in gainers:
        for target in victories:
            if not (target.scores_deck_size and reachable(gainer, target, reduction)):
                continue
            for copies in (2, 4, 10):
                for chain in (0, copies):
                    gains = ((gainer.name, chain),) if chain else ()
                    yield DeckPlan(
                        "Pile rush",
                        _build((gainer, copies)),
                        gainer.name,
                        gains + ((target.name, 0), ("Estate", 0)),
                        (target.name,),
                    )

    for bonus in (c for c in cards if c.scores_on_gain):
        victory = bonus.scores_on_gain == "victory"
        scoring = (
            victories if victory else [c for c in cards if c.is_action and c.cost <= 4]
        )
        if not scoring:
            continue
        synergy = next((c for c in cards if c.draws_per_victory and victory), None)
        targets = tuple(c.name for c in scoring if c.actions and c.draw) or (
            scoring[0].name,
        )
        points = targets + (("Estate",) if victory else ())
        sources = [
            g for g in gainers if any(reachable(g, t, reduction) for t in scoring)
        ]
        for gainer in sources or [None]:
            gain_order = list(
                dict.fromkeys(
                    [
                        "Province",
                        *targets,
                        *(t.name for t in scoring),
                        "Duchy",
                        "Estate",
                    ]
                )
            )
            gains = tuple((n, 0) for n in gain_order) if gainer else ()
            for size in (2, 4, 6):
                core = ((bonus, size), (gainer, 3), (synergy, size))
                yield DeckPlan(
                    "Gain scoring",
                    _build(*core),
                    gainer.name if gainer else None,
                    gains,
                    points,
                    9,
                    silver=2,
                )
                support = ((draw, 3), (buys, 2), (discount, 2), (village, 2))
                yield DeckPlan(
                    "Gain scoring",
                    _build(*core, *support),
                    gainer.name if gainer else None,
                    gains,
                    points,
                    12,
                    silver=2,
                )

    # Pair an attack with a cantrip that funds extra buys. Both the cap and
    # the priority relative to Gold matter even with a minimal economy.
    if buys and buys.actions:
        for attack in (c for c in cards if c.is_attack and c != buys):
            for n in (2, 3):
                yield DeckPlan(
                    "Attack with extra buys",
                    _build((buys, n), (attack, n)),
                    gold_first=True,
                    silver=10,
                )

    # A stronger terminal draw card can mask a self-sustaining alternative.
    # Only the draw engine needs this constraint (scoring plans above can
    # still use a single terminal).
    if not village:
        draw = next((c for c in draws if c.actions), None)

    if draw:
        payload = max(
            (c for c in cards if c != draw and c.coins >= 2),
            key=lambda c: (c.coins, c.buys),
            default=None,
        )
        multiplier = next((c for c in cards if c.is_multiplier), None)
        trash = next((c for c in cards if c.is_trasher and not c.is_gainer), None)
        gainer = next(
            (
                c
                for c in gainers
                if reachable(c, draw, reduction)
                or (village and reachable(c, village, reduction))
            ),
            None,
        )
        if not village:
            # Try simple pairings without also committing to a terminal
            # payload and extra buys. A multiplier needs a target in hand.
            for helper in (trash, multiplier):
                if helper and helper != draw:
                    yield DeckPlan(
                        "Draw engine",
                        _build((helper, 1), (draw, 4)),
                        opening=helper.name if helper == trash else None,
                        gold_first=True,
                        silver=6,
                    )
        for n in (3, 6):
            core = (
                ((village, n), (draw, n))
                if not draw.actions
                else ((draw, n), (village, 2))
            )
            for helper in dict.fromkeys((None, gainer, trash)):
                opening = helper.name if helper else None
                build = _build(
                    (helper, 1), *core, (multiplier, 2), (payload, 2), (buys, 2)
                )
                gains = (
                    _build(*core, (payload, 2)) if helper and helper == gainer else ()
                )
                yield DeckPlan(
                    "Draw engine",
                    build,
                    opening,
                    gains,
                    score_turn=10 if n == 3 else 14,
                )


def interaction_plans(board: BoardConfig) -> Iterator[DeckPlan]:
    """Probe live prices, thinning, conditional gains and multiplier partners."""
    cards = kingdom_capabilities(board.kingdom_cards)
    actions = [c for c in cards.values() if c.is_action]
    payloads = sorted(
        (c for c in actions if not c.is_multiplier),
        key=lambda c: (-c.draw - c.coins - c.buys - c.is_attack, c.name),
    )
    support = next((c for c in payloads if c.actions and c.draw), None)
    draw = next((c for c in payloads if c.draw >= 2), None)
    buys = next((c for c in payloads if c.buys), None)
    if chapel := cards.get("Chapel"):
        for floor in (3, 5, 7):
            for partner in (None, draw or support):
                if partner != chapel:
                    yield DeckPlan(
                        "Early thinning",
                        _build((chapel, 1), (partner, 2)),
                        opening="Chapel",
                        copper_floor=floor,
                        silver=6,
                    )
    if haggler := cards.get("Haggler"):
        for partner in (None, support or draw):
            yield DeckPlan(
                "Purchase bonus",
                _build((haggler, 1), (partner, 3)),
                gains=_build((partner, 3)) + (("Gold", 0), ("Silver", 0)),
                silver=6,
            )
    for multiplier in (c for c in actions if c.is_multiplier):
        for target in payloads[:2]:
            yield DeckPlan(
                "Repeated actions",
                ((target.name, 1), (multiplier.name, 2), (target.name, 4)),
                silver=5,
            )
    for name in ("Highway", "Peddler", "City Quarter"):
        if name not in cards:
            continue
        partner = next((c for c in payloads if c.name != name and c.draw), None)
        for count in (2, 5):
            yield DeckPlan(
                "Action density",
                _build((partner, 1), (cards[name], count), (buys, 2), (support, 3)),
                score_turn=7,
                silver=5,
                peddler_actions=(2 if count == 2 else 3) if name == "Peddler" else 0,
            )
