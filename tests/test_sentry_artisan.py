"""Decisions that make the Sentry and Artisan engine work together."""

import pytest

from dominion.ai.gain_context import FreeGainContext
from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from dominion.strategy.strategies.sentry_artisan import SentryArtisan
from tests.card_conservation import inventory
from tests.test_shared_card_tactics import make_state


def cards(*names):
    return [get_card(name) for name in names]


def test_artisan_uses_free_gain_and_keeps_a_playable_laboratory():
    state, player = make_state(SentryArtisan(), names=("Silver", "Laboratory", "Duchy"))
    player.hand = cards("Estate", "Silver")
    player.deck = cards("Silver")
    player.actions = 1
    before = inventory(state)
    get_card("Artisan").play_effect(state)
    assert [c.name for c in player.hand] == ["Silver", "Laboratory"]
    assert player.deck[-1].name == "Estate"
    assert state.supply["Laboratory"] == 9
    assert inventory(state) == before


def test_artisan_respects_live_costs_and_reports_gain_to_hand():
    class CheckMenu(EnhancedStrategy):
        def choose_free_gain(self, state, player, choices, context):
            assert (context.source, context.destination) == ("Artisan", "hand")
            assert {c.name for c in choices} == {"Gold", "Silver"}
            return get_card("Gold")

    state, player = make_state(CheckMenu(), names=("Gold", "Silver", "Province", "Alchemist"))
    player.cost_reduction = 1
    player.hand = cards("Estate")
    get_card("Artisan").play_effect(state)
    assert [c.name for c in player.hand + player.deck[-1:]].count("Gold") == 1
    assert state.supply["Gold"] == 9
    assert not player.discard


def test_artisan_uses_separate_priorities_and_topdecks_even_without_a_gain():
    strategy = EnhancedStrategy()
    strategy.gain_priority = [PriorityRule("Silver")]
    strategy.free_gain_priority = [PriorityRule("Sentry")]
    state, player = make_state(strategy, names=("Silver", "Sentry"))
    get_card("Artisan").play_effect(state)
    assert player.deck[-1].name == "Sentry"
    state.supply = {"Gold": 1}
    player.hand = cards("Copper")
    get_card("Artisan").play_effect(state)
    assert not player.hand
    assert player.deck[-1].name == "Copper"


def test_doubled_artisan_counts_first_topdeck_toward_second_gain():
    state, player = make_state(SentryArtisan(), names=("Sentry", "Laboratory"))
    player.actions = 0
    player.hand = cards("Artisan", "Copper")
    player.deck = cards("Sentry")
    before = inventory(state)
    get_card("Throne Room").play_effect(state)
    assert [c.name for c in player.deck] == ["Sentry", "Sentry", "Laboratory"]
    assert player.gained_cards_this_turn == ["Sentry", "Laboratory"]
    assert inventory(state) == before


@pytest.mark.parametrize("provinces, income, trash", [(8, 6, {"Copper", "Estate"}), (4, 5, set())])
def test_sentry_protects_late_points_and_low_income(provinces, income, trash):
    state, player = make_state(SentryArtisan(), names=("Province",))
    state.supply["Province"] = provinces
    player.deck = cards("Copper", "Estate")
    player.hand = cards(*(["Copper"] * income))
    before = inventory(state)
    get_card("Sentry").play_effect(state)
    assert {c.name for c in state.trash} == trash
    if not trash:
        assert player.deck[-1].name == "Copper"
        assert player.discard[-1].name == "Estate"
    assert inventory(state) == before


def test_throne_room_doubles_laboratory_then_plays_both_artisans():
    state, player = make_state(SentryArtisan(), names=("Duchy", "Province"))
    state.supply["Province"] = 1
    player.hand = cards("Artisan", "Throne Room", "Laboratory", "Artisan")
    player.actions = 1
    state.phase = "action"
    before = inventory(state)
    state.handle_action_phase()
    assert player.gained_cards_this_turn == ["Duchy", "Duchy"]
    assert [c.name for c in player.in_play] == ["Throne Room", "Laboratory", "Artisan", "Artisan"]
    assert player.actions == 0
    assert inventory(state) == before


def test_engine_delays_throne_room_and_additional_artisans_until_supported():
    state, player = make_state(SentryArtisan(), names=("Province",))
    state.supply["Province"] = 8
    player.deck = cards("Silver", "Silver", "Sentry")
    four = cards("Throne Room", "Silver", "Candlestick Maker")
    six = cards("Artisan", "Laboratory", "Gold")
    assert player.ai.choose_buy(state, four).name == "Silver"
    assert player.ai.choose_buy(state, six).name == "Artisan"
    player.deck.extend(cards("Artisan", "Sentry", "Gold", "Copper"))
    assert player.ai.choose_buy(state, four).name == "Throne Room"
    assert player.ai.choose_buy(state, six).name == "Laboratory"
    player.deck.append(get_card("Laboratory"))
    assert player.ai.choose_buy(state, six).name == "Artisan"


def test_artisan_shifts_from_sentries_to_draw_to_throne_rooms_then_points():
    state, player = make_state(SentryArtisan(), names=("Province",))
    state.supply["Province"] = 8
    options = cards("Sentry", "Laboratory", "Throne Room", "Duchy")

    def pick():
        context = FreeGainContext.build(state, player, "Artisan", destination="hand")
        return player.ai.choose_free_gain(state, player, options, context).name

    assert pick() == "Sentry"
    player.deck = cards("Sentry", "Sentry")
    assert pick() == "Laboratory"
    player.deck.extend(cards("Laboratory", "Laboratory"))
    assert pick() == "Throne Room"
    state.supply["Province"] = 1
    assert pick() == "Duchy"


def test_contested_laboratory_split_does_not_postpone_provinces_indefinitely():
    state, player = make_state(SentryArtisan(), names=("Province", "Laboratory"))
    state.supply.update(Province=8, Laboratory=0)
    player.deck = cards(*(["Laboratory"] * 5))
    assert player.ai.choose_buy(state, cards("Gold", "Province")).name == "Province"


def test_competing_player_changes_both_purchase_and_free_gain_limits():
    state, player = make_state(SentryArtisan(adapt_to_split=True), names=(
        "Laboratory", "Artisan", "Throne Room", "Province",
    ))
    player.deck = cards("Sentry", "Sentry", "Artisan", "Throne Room",
                        "Laboratory", "Laboratory", "Laboratory", "Laboratory")
    state.supply.update(Laboratory=6, Artisan=9, Province=8)
    options = cards("Artisan", "Laboratory", "Throne Room")
    context = FreeGainContext.build(state, player, "Artisan", destination="hand")
    assert player.ai.choose_buy(state, options).name == "Artisan"
    assert player.ai.choose_free_gain(state, player, options[1:], context).name == "Throne Room"
    state.supply["Laboratory"] -= 1
    assert player.ai.choose_buy(state, options).name == "Laboratory"
    assert player.ai.choose_free_gain(state, player, options[1:], context).name == "Laboratory"
