"""Cards removed from later Dominion editions."""

# Retired Kingdom cards and Tournament's Prizes; wording/art changes and
# renames (such as Harem -> Farm) are not edition removals.
# Lists are published in Temple Gates Games' first-edition packs:
# https://store.steampowered.com/app/1131620/Dominion/ (Content For This Game).
SECOND_EDITION_REMOVED_CARDS = frozenset({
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
