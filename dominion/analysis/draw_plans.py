"""Search combinations around draw that replaces its own Action."""

from collections.abc import Iterator
from itertools import product
from random import Random

from dominion.analysis.card_capabilities import CardCapabilities, kingdom_capabilities
from dominion.analysis.deck_plans import reachable
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.boards.loader import BoardConfig
from dominion.strategy.card_policies import draw_policies
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule


def _combinations(cards: list[CardCapabilities], discount: int):
    """Combine roles independently. One card can fill a slot only once."""
    for draw in cards:
        if not (draw.is_action and draw.actions and draw.draw >= 2):
            continue
        others = [c for c in cards if c != draw]
        # Replaying +1 Action twice spends only the Action for the multiplier.
        # It can therefore support extra terminals even without a village.
        roles = (
            [c for c in others if c.gain_limit and reachable(c, draw, discount)],
            [c for c in others if c.is_action and c.actions and c.is_trasher],
            [c for c in others if c.is_action and (c.is_multiplier or c.actions >= 2)],
            [c for c in others if c.buys and (c.actions or c.is_treasure)],
        )
        for helpers in product(*([None, *choices] for choices in roles)):
            used = [c for c in helpers if c]
            if used and len(set(used)) == len(used):
                yield draw, *helpers


def _compile(
    draw: CardCapabilities,
    gainer: CardCapabilities | None,
    trash: CardCapabilities | None,
    actions: CardCapabilities | None,
    buy: CardCapabilities | None,
    *,
    depth: int,
    discount: int,
) -> EnhancedStrategy:
    player = EnhancedStrategy()
    player.name = "Chained draw"
    # Compare short and long builds. More plays per turn make room for
    # more gainers. Delay extra copies until there is draw to find them.
    support = depth // 4
    gainers = 1 + support if actions or draw.actions > 1 else 1
    targets = [
        (draw, depth),
        (gainer, gainers),
        (trash, support),
        (actions, support),
        (buy, 1),
    ]
    player.description = (
        "Chained draw. "
        + ", ".join(f"{n} {card.name}" for card, n in targets if card)
        + ". Score sooner if piles run low."
    )
    order = [c for c in (actions, draw, trash, buy, gainer) if c]
    player.card_decision_policies = draw_policies({c.name for c in order})
    player.action_priority = [Rule(c.name) for c in order if c.is_action]
    player.treasure_priority = [
        *(Rule(c.name) for c in order if c.is_treasure),
        Rule("Gold"),
        Rule("Silver"),
        Rule("Copper"),
    ]
    player.trash_priority = [
        Rule("Curse"),
        Rule("Estate", Rule.provinces_left(">", 3)),
        Rule("Copper", Rule.treasure_value_in_deck(">=", 6)),
    ]

    # An opponent can empty the pile before we reach the intended size.
    empty = Rule.pile_count(draw.name, "==", 0)
    scoring = Rule.or_(
        Rule.has_cards([draw.name], depth),
        empty,
        Rule.provinces_left("<=", 4),
        Rule.resources("turns_taken", ">=", 16),
    )
    purchases = [
        Rule("Province", scoring),
        Rule("Duchy", Rule.provinces_left("<=", 3)),
        Rule("Estate", Rule.provinces_left("<=", 1)),
    ]
    gains = [Rule("Duchy", Rule.or_(empty, Rule.provinces_left("<=", 1)))]
    if gainer:
        purchases.append(Rule(gainer.name, Rule.max_in_deck(gainer.name, 1)))
    if trash:
        thin = Rule(trash.name, Rule.max_in_deck(trash.name, support))
        purchases.append(thin)
        if gainer and reachable(gainer, trash, discount):
            gains.append(thin)
    # Stop investing in the next round of gains when another player
    # takes the pieces we need. The first copy can still build the deck.
    uncontested = Rule.uncontested_piles([c.name for c in (draw, gainer) if c])
    if gainer and gainers > 1:
        purchases.append(
            Rule(
                gainer.name,
                Rule.and_(
                    uncontested,
                    Rule.max_in_deck(gainer.name, gainers),
                    Rule.deck_count_diff(draw.name, gainer.name, ">=", 0),
                ),
            )
        )
    # Reserve cheaper helpers for weak hands. Equally expensive or
    # costlier helpers would never get bought behind uncapped draw.
    fallback = []
    purchases.append(Rule("Gold", Rule.treasure_value_in_deck("<", 8)))
    if actions:
        # Require targets before taking a multiplier. A free gain competes
        # directly with draw, so reserve more targets before diverting one.
        sources = [c.name for c in (draw, trash) if c]

        def action_rule(minimum):
            return Rule(
                actions.name,
                Rule.and_(
                    Rule.max_in_deck(actions.name, support),
                    Rule.or_(Rule.max_in_deck(actions.name, 1), uncontested),
                    Rule.deck_group_diff(sources, [actions.name] * 2, ">=", minimum),
                ),
            )

        priority = purchases if actions.cost >= draw.cost else fallback
        priority.append(action_rule(2))
        if gainer and reachable(gainer, actions, discount):
            gains.append(action_rule(4))
    if buy and buy.cost >= 3:
        limit = Rule.max_in_deck(buy.name, 1)
        if buy.cost >= draw.cost:
            purchases.append(
                Rule(buy.name, Rule.and_(limit, Rule.has_cards([draw.name], 2)))
            )
        else:
            fallback.append(Rule(buy.name, limit))
    purchases.extend([Rule(draw.name), Rule("Gold"), *fallback])
    purchases.append(
        Rule(
            "Silver",
            Rule.and_(
                Rule.max_in_deck("Silver", 3),
                Rule.or_(
                    Rule.resources("turns_taken", "<=", 4),
                    Rule.treasure_value_in_deck("<", 9),
                ),
            ),
        )
    )
    if buy and buy.cost < 3:
        purchases.append(Rule(buy.name, Rule.max_in_deck(buy.name, 1)))
    player.gain_priority = purchases
    if gainer:
        player.free_gain_priority = [
            *gains,
            Rule(draw.name),
            Rule("Duchy"),
            Rule("Silver"),
        ]
    return player


def draw_plans(
    board: BoardConfig, rng: Random
) -> Iterator[tuple[str, EnhancedStrategy]]:
    """Sample at most 16 distinct sets of helpers, testing two sizes apiece."""
    caps = kingdom_capabilities(board.kingdom_cards)
    if "Colony" in caps:
        return
    cards = sorted(
        (c for c in caps.values() if c.name not in BASE_SUPPLY_CARDS),
        key=lambda c: (c.cost, c.name),
    )
    options = list(_combinations(cards, board.card_cost_reduction))
    for group in rng.sample(options, min(len(options), 16)):
        for depth in (4, 8):
            player = _compile(*group, depth=depth, discount=board.card_cost_reduction)
            yield group[0].name, player
