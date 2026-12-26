from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.reporting.card_metadata import _card_expansion


def test_printed_expansions():
    expected = {
        "Village": "Base", "Copper": "Base", "Province": "Base",
        "Colony": "Prosperity", "Potion": "Alchemy", "Hovel": "Dark Ages",
        "Advisor": "Cornucopia & Guilds", "Joust": "Cornucopia & Guilds",
        "Sauna": "Promo", "Astrolabe": "Seaside", "Collection": "Prosperity",
        "Fisherman": "Menagerie", "Snowy Village": "Menagerie",
        "Mill": "Intrigue", "Trading Post": "Intrigue", "Pilgrim": "Plunder",
        "Taskmaster": "Plunder", "Wealthy Village": "Plunder",
        "Tea House": "Rising Sun", "Plunder": "Empires",
    }
    for name, expansion in expected.items():
        assert _card_expansion(name) == expansion


def test_retired_cards_exclude_retained_and_renamed_cards():
    retired = SECOND_EDITION_REMOVED_CARDS
    assert len(retired) == 51
    assert {"Adventurer", "Scout", "Sea Hag", "Goons", "Cache", "Doctor", "Tournament", "Princess"} <= retired
    assert not {"Farm", "Fairgrounds", "Joust", "Coronet", "Village", "Colony"} & retired
