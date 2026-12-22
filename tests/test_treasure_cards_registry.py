from dominion.cards.base_card import CardType
from dominion.cards.registry import CARD_TYPES, get_card

EXPECTED_TREASURE_CARDS = {
    "Amphora",
    "Anvil",
    "Bank",
    "Cache",
    "Capital",
    "Cauldron",
    "Charm",
    "Collection",
    "Contraband",
    "Copper",
    "Counterfeit",
    "Crown",
    "Crystal Ball",
    "Doubloons",
    "Endless Chalice",
    "Farm",
    "Figurehead",
    "Fool's Gold",
    "Fortune",
    "Gold",
    "Hammer",
    "Hoard",
    "Horn of Plenty",
    "Ill-Gotten Gains",
    "Insignia",
    "Investment",
    "Jewels",
    "Loan",
    "Masterpiece",
    "Orb",
    "Platinum",
    "Plunder",
    "Prize Goat",
    "Puzzle Box",
    "Quarry",
    "Rocks",
    "Royal Seal",
    "Sextant",
    "Shield",
    "Silver",
    "Spell Scroll",
    "Spoils",
    "Staff",
    "Stash",
    "Sword",
    "Talisman",
    "Tiara",
    "Venture",
    "War Chest",
    "Astrolabe",
    "Coronet",
    "Diadem",
    "Huge Turnip",
    "Pickaxe",
    "Rice",
    "Humble Castle",
    "Ducat",
    "Scepter",
    "Spices",
    "Stockpile",
    "Supplies",
    # Nocturne Heirlooms
    "Cursed Gold",
    "Goat",
    "Haunted Mirror",
    "Lucky Coin",
    "Magic Lamp",
    "Pasture",
    "Pouch",
    # Nocturne kingdom Treasures
    "Idol",
    # Plunder treasures
    "Buried Treasure",
    "Cage",
    "Crucible",
    "Abundance",
    "Figurine",
    "Gondola",
    "Jewelled Egg",
    "King's Cache",
    "Pendant",
    "Rope",
    "Sack of Loot",
    "Silver Mine",
    "Tools",
    "Bauble",
    "Contract",
    "Sunken Treasure",
    # Adventures
    "Coin of the Realm",
    "Relic",
    "Treasure Trove",
    # Alchemy
    "Potion",
    "Philosopher's Stone",
}

MULTI_TYPE_TREASURES = {
    "Coronet": {CardType.ACTION, CardType.TREASURE, CardType.REWARD},
    "Diadem": {CardType.TREASURE, CardType.PRIZE},
    "Huge Turnip": {CardType.TREASURE, CardType.REWARD},
    "Scepter": {CardType.TREASURE, CardType.COMMAND},
    "Doubloons": {CardType.TREASURE, CardType.LOOT},
    "Hammer": {CardType.TREASURE, CardType.LOOT},
    "Insignia": {CardType.TREASURE, CardType.LOOT},
    "Orb": {CardType.TREASURE, CardType.LOOT},
    "Prize Goat": {CardType.TREASURE, CardType.LOOT},
    "Puzzle Box": {CardType.TREASURE, CardType.LOOT},
    "Sextant": {CardType.TREASURE, CardType.LOOT},
    "Staff": {CardType.TREASURE, CardType.LOOT},
    "Sunken Treasure": {CardType.TREASURE, CardType.ODYSSEY},
    "Amphora": {CardType.TREASURE, CardType.LOOT, CardType.DURATION},
    "Astrolabe": {CardType.TREASURE, CardType.DURATION},
    "Cauldron": {CardType.TREASURE, CardType.ATTACK},
    "Crown": {CardType.ACTION, CardType.TREASURE},
    "Endless Chalice": {CardType.TREASURE, CardType.LOOT, CardType.DURATION},
    "Farm": {CardType.TREASURE, CardType.VICTORY},
    "Figurehead": {CardType.TREASURE, CardType.LOOT, CardType.DURATION},
    "Fool's Gold": {CardType.TREASURE, CardType.REACTION},
    "Jewels": {CardType.TREASURE, CardType.LOOT, CardType.DURATION},
    "Shield": {CardType.TREASURE, CardType.LOOT, CardType.REACTION},
    "Spell Scroll": {CardType.TREASURE, CardType.LOOT, CardType.ACTION},
    "Sword": {CardType.TREASURE, CardType.LOOT, CardType.ATTACK},
    "Humble Castle": {CardType.TREASURE, CardType.VICTORY, CardType.CASTLE},
    # Nocturne Heirlooms (all also have HEIRLOOM type)
    "Cursed Gold": {CardType.TREASURE, CardType.HEIRLOOM},
    "Goat": {CardType.TREASURE, CardType.HEIRLOOM},
    "Haunted Mirror": {CardType.TREASURE, CardType.HEIRLOOM},
    "Lucky Coin": {CardType.TREASURE, CardType.HEIRLOOM},
    "Magic Lamp": {CardType.TREASURE, CardType.HEIRLOOM},
    "Pasture": {CardType.TREASURE, CardType.VICTORY, CardType.HEIRLOOM},
    "Pouch": {CardType.TREASURE, CardType.HEIRLOOM},
    # Nocturne kingdom Treasures
    "Idol": {CardType.TREASURE, CardType.ATTACK, CardType.FATE},
    "Buried Treasure": {CardType.TREASURE, CardType.DURATION},
    "Cage": {CardType.TREASURE, CardType.DURATION},
    "Abundance": {CardType.TREASURE, CardType.DURATION},
    "Gondola": {CardType.TREASURE, CardType.DURATION},
    "Rope": {CardType.TREASURE, CardType.DURATION},
    "Bauble": {CardType.TREASURE, CardType.LIAISON},
    "Contract": {CardType.TREASURE, CardType.DURATION, CardType.LIAISON},
    "Coin of the Realm": {CardType.TREASURE, CardType.RESERVE},
    "Relic": {CardType.TREASURE, CardType.ATTACK},
}


def test_registered_treasures_match_expected():
    actual = {
        name for name, cls in CARD_TYPES.items() if CardType.TREASURE in cls().types
    }
    assert actual == EXPECTED_TREASURE_CARDS


def test_treasure_card_types_are_correct():
    for name in EXPECTED_TREASURE_CARDS:
        card = get_card(name)
        expected_types = MULTI_TYPE_TREASURES.get(name, {CardType.TREASURE})
        assert set(card.types) == expected_types


def test_basic_treasures_have_expected_stats():
    copper = get_card("Copper")
    silver = get_card("Silver")
    gold = get_card("Gold")

    assert copper.cost.coins == 0
    assert copper.stats.coins == 1
    assert copper.starting_supply(None) == 60

    assert silver.cost.coins == 3
    assert silver.stats.coins == 2
    assert silver.starting_supply(None) == 40

    assert gold.cost.coins == 6
    assert gold.stats.coins == 3
    assert gold.starting_supply(None) == 30
