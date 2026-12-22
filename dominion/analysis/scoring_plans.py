"""Give a promising draw deck alternatives for scoring twice in one turn."""

from copy import deepcopy
from dataclasses import replace

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.deck_plans import reachable
from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import PriorityRule as Rule


def _before_terminals(player, cards, card):
    # Leave draw that replaces its Action and multipliers in front.
    # Play the finishing card before a terminal gainer.
    order = player.action_priority
    index = next(
        (
            i
            for i, rule in enumerate(order)
            if rule.card in cards
            and not cards[rule.card].actions
            and not cards[rule.card].is_multiplier
        ),
        len(order),
    )
    order.insert(index, Rule(card.name))


def _add_buy(player, cards, buy, draw):
    if any(r.card == buy.name for r in player.gain_priority):
        return
    if buy.is_treasure:
        player.treasure_priority.insert(0, Rule(buy.name))
    else:
        _before_terminals(player, cards, buy)
    limit = Rule.max_in_deck(buy.name, 1)
    if buy.cost < draw.cost:
        player.gain_priority.append(Rule(buy.name, limit))
    else:
        i = next(i for i, r in enumerate(player.gain_priority) if r.card == draw.name)
        player.gain_priority.insert(
            i, Rule(buy.name, Rule.and_(limit, Rule.has_cards([draw.name], 2)))
        )


def scoring_plans(board, parent):
    """Derive routes from the deck's draw pile and reachable kingdom cards.

    Compare gaining an upgrader when draw runs out, taking one a little
    sooner, buying one, and funding multiple purchases with Treasure.
    Use these in parent matches: a money opponent can leave every pile alone.
    """
    if parent.family not in ("Chained draw", "Draw engine"):
        return
    cards = kingdom_capabilities(board.kingdom_cards)
    if "Colony" in cards:
        return
    targets = {r.card for r in parent.player.gain_priority}
    built = [c for name, c in cards.items() if name in targets]
    draw = max(
        (c for c in built if c.draw >= 2 and c.is_action),
        key=lambda c: (c.name == parent.focal, c.draw, c.name),
        default=None,
    )
    if not draw:
        return
    upgrades = sorted(
        (c for c in cards.values() if c.province_upgrade),
        key=lambda c: (-c.coins, c.cost, c.name),
    )
    sources = sorted((c for c in built if c.gain_limit), key=lambda c: c.name)
    buy = min(
        (c for c in cards.values() if c.buys and (c.actions or c.is_treasure)),
        key=lambda c: (c.name not in targets, c.cost, c.name),
        default=None,
    )

    def proposal(player, note):
        player.description = f"{parent.label} {note}"
        # Further adjustments should keep the compiled rules instead of
        # rebuilding the original deck and losing the scoring decisions.
        return replace(parent, player=player, label=player.description, plan=None)

    def upgrade_trials(upgrade):
        base = deepcopy(parent.player)
        base.card_decision_policies = {
            **(base.card_decision_policies or {}),
            upgrade.province_upgrade: {"preserve_purchases": True},
        }
        if upgrade.name in targets:
            yield proposal(base, f"Use {upgrade.name} to gain extra Provinces.")
            return
        free = [g for g in sources if reachable(g, upgrade, board.card_cost_reduction)]
        pile = draw.name
        shared = Rule.not_(Rule.uncontested_piles([pile, *(g.name for g in free)]))
        # Try both pile pressure and the player's own transition to scoring.
        for remaining, via_gain in ((0, True), (2, True), (2, False), (None, False)):
            if via_gain and not free:
                continue
            player = deepcopy(base)
            if remaining is None:
                timing = Rule.has_cards(["Province"], 1)
                trigger = "after the first Province"
            elif remaining:
                timing = Rule.pile_count(pile, "<=", remaining)
                trigger = f"when the {pile} pile has at most {remaining} cards"
            else:
                timing = Rule.and_(Rule.pile_count(pile, "==", 0), shared)
                trigger = f"when the contested {pile} pile empties"
            when = Rule.and_(
                Rule.max_in_deck(upgrade.name, 1),
                Rule.provinces_left(">", 1),
                timing,
            )
            take = Rule(upgrade.name, when)
            if via_gain:
                gains = player.free_gain_priority
                player.free_gain_priority = [
                    take,
                    *(player.gain_priority if gains is None else gains),
                ]
                route = "Gain"
            else:
                i = next(
                    i
                    for i, r in enumerate(player.gain_priority)
                    if r.card not in ("Province", "Duchy", "Estate")
                )
                player.gain_priority.insert(i, take)
                route = "Buy"
            _before_terminals(player, cards, upgrade)
            note = f"{route} one {upgrade.name} {trigger}. Upgrade for extra Provinces."
            yield proposal(player, note)
            if buy and buy.name not in targets and remaining == 0:
                combined = deepcopy(player)
                _add_buy(combined, cards, buy, draw)
                yield proposal(combined, f"{note} Add one {buy.name}.")

    streams = [upgrade_trials(card) for card in upgrades]
    for stream in streams:
        if first := next(stream, None):
            yield first
    if buy:
        player = deepcopy(parent.player)
        _add_buy(player, cards, buy, draw)
        cost = max(0, get_card("Province").cost.coins - board.card_cost_reduction)
        # Take the second Province too, even when the original deck's
        # single-Province trigger has not yet fired.
        player.gain_priority.insert(
            0,
            Rule(
                "Province",
                Rule.or_(
                    Rule.can_buy_copies("Province", 2), Rule.has_cards(["Province"], 1)
                ),
            ),
        )
        i = next(i for i, r in enumerate(player.gain_priority) if r.card == draw.name)
        player.gain_priority.insert(
            i,
            Rule(
                "Gold",
                Rule.and_(
                    Rule.has_cards([draw.name], 2),
                    Rule.treasure_value_in_deck("<", 2 * cost),
                ),
            ),
        )
        yield proposal(player, f"Use {buy.name} and Gold to buy two Provinces.")
    for stream in streams:
        yield from stream
