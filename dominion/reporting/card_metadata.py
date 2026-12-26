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


# Retired Kingdom cards and Tournament's Prizes; wording/art changes and
# renames (such as Harem -> Farm) are not edition removals.
# Lists are published in Temple Gates Games' first-edition packs:
# https://store.steampowered.com/app/1131620/Dominion/ (Content For This Game).
_SECOND_EDITION_REMOVED_CARDS = frozenset({
    # Base
    "Adventurer", "Chancellor", "Feast", "Spy", "Thief", "Woodcutter",
    # Intrigue
    "Coppersmith", "Great Hall", "Saboteur", "Scout", "Secret Chamber", "Tribute",
    # Seaside
    "Ambassador", "Embargo", "Explorer", "Ghost Ship", "Navigator", "Pearl Diver",
    "Pirate Ship", "Sea Hag",
    # Prosperity
    "Contraband", "Counting House", "Goons", "Loan", "Mountebank", "Royal Seal",
    "Talisman", "Trade Route", "Venture",
    # Hinterlands
    "Cache", "Duchess", "Embassy", "Ill-Gotten Gains", "Mandarin", "Noble Brigand",
    "Nomad Camp", "Oracle", "Silk Road",
    # Cornucopia & Guilds, including Prizes
    "Farming Village", "Fortune Teller", "Harvest", "Horse Traders", "Tournament",
    "Bag of Gold", "Diadem", "Followers", "Princess", "Trusty Steed",
    "Doctor", "Masterpiece", "Taxman",
})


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
