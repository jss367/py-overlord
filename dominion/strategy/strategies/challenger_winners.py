"""Frozen policies from the eight-board challenger benchmark.

Keep these recipes independent of the search so that they remain usable as
controls when the proposal generator changes.
"""

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule
from dominion.strategy.strategies import calibration_known_best
from dominion.strategy.strategies.big_money import BigMoneyStrategy
from dominion.strategy.strategies.suzhou_groundskeeper import SuzhouGroundskeeper


def create_suzhou_great_hall_engine() -> EnhancedStrategy:
    player = SuzhouGroundskeeper(
        groundskeeper=4,
        ironworks=3,
        bridge=2,
        village=2,
        crossroads=4,
        laboratory=3,
        market=2,
        nobles=0,
        great_hall=99,
        mill=4,
        silver=2,
        gold=99,
        green=12,
        duchy=4,
        estate_vp=True,
        green_gate=0,
        opening="Ironworks",
    )
    player.name = "Suzhou Great Hall Engine"
    player.description = (
        "Open Ironworks and build toward four Groundskeepers. Use Ironworks to "
        "take Great Hall ahead of Mill while buying engine pieces."
    )
    player.free_gain_priority = [
        Rule(card)
        for card in ("Province", "Great Hall", "Mill", "Nobles", "Duchy", "Estate")
    ]
    return player


def create_buy_workshop_gain_gardens() -> EnhancedStrategy:
    player = calibration_known_best.create_workshop_first_gardens()
    player.name = "Buy Workshop Gain Gardens"
    player.description = (
        "Buy Workshop ahead of Gardens. Use Workshop to gain Gardens, then Estates."
    )
    player.free_gain_priority = [
        Rule(card) for card in ("Province", "Duchy", "Gardens", "Estate")
    ]
    return player


def _money(name, card, *, before_gold, estate):
    player = BigMoneyStrategy()
    player.name = name
    order = "before" if before_gold else "after"
    player.description = (
        f"Buy up to two copies of {card} {order} Gold and ahead of Silver. Take Provinces "
        f"whenever possible, Duchies at four Provinces left and Estates at {estate}."
    )
    target = Rule(card, Rule.max_in_deck(card, 2))
    player.gain_priority = [
        Rule("Province"),
        Rule("Duchy", Rule.provinces_left("<=", 4)),
        Rule("Estate", Rule.provinces_left("<=", estate)),
        *([target, Rule("Gold")] if before_gold else [Rule("Gold"), target]),
        Rule("Silver"),
    ]
    player.action_priority = [Rule(card)]
    player.trash_priority = [
        Rule("Curse"),
        Rule("Estate", Rule.provinces_left(">", 2)),
        Rule("Copper", Rule.treasure_value_in_deck(">", 7)),
    ]
    return player


def create_double_witch_early_estates() -> EnhancedStrategy:
    return _money("Double Witch Early Estates", "Witch", before_gold=True, estate=3)


def create_double_courtier_money() -> EnhancedStrategy:
    return _money("Double Courtier Money", "Courtier", before_gold=False, estate=3)


def create_gold_before_margrave() -> EnhancedStrategy:
    return _money("Gold Before Margrave", "Margrave", before_gold=False, estate=2)
