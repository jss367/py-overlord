"""Card groups and printed expansion labels for the coverage report."""

from dominion.cards.registry import get_card
from dominion.simulation.strategy_battle import BASIC_CARDS

# Board extraction treats conditional base piles as references; the report's
# visibility filter groups them with the other basic and starting cards.
REPORT_BASIC_CARDS = BASIC_CARDS | {"Colony", "Platinum", "Potion"}


# These implementations live outside their printed expansion's package.
_EXPANSION_OVERRIDES = {
    "Astrolabe": "Seaside",
    "Collection": "Prosperity",
    "Fisherman": "Menagerie",
    "Highwayman": "Allies",
    "Mill": "Intrigue",
    "Pilgrim": "Plunder",
    "Snowy Village": "Menagerie",
    "Taskmaster": "Plunder",
    "Trading Post": "Intrigue",
    "Wandering Minstrel": "Dark Ages",
    "Wealthy Village": "Plunder",
}


def _card_expansion(name: str) -> str:
    card = get_card(name)
    if card.name in _EXPANSION_OVERRIDES:
        return _EXPANSION_OVERRIDES[card.name]
    package = type(card).__module__.split(".")[2]
    return {
        "base_set": "Base",
        "treasures": "Base",
        "victory": "Base",
        "cornucopia": "Cornucopia & Guilds",
        "guilds": "Cornucopia & Guilds",
        "promo": "Promo",
    }.get(package, package.replace("_", " ").title())
