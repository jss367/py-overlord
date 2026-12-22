"""Butcher gains one replacement and spends just the necessary Coffers."""

import pytest

from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from tests.card_conservation import inventory
from tests.test_shared_card_tactics import make_state


@pytest.mark.parametrize(
    "trash, target, saved, remaining",
    [
        ("Estate", "Silver", 0, 1),
        ("Gold", "Province", 0, 0),
        ("Estate", "Province", 4, 0),
        ("Butcher", "Duchy", 0, 2),
        ("Gold", "Silver", 1, 3),
    ],
)
def test_butcher_pays_once_and_gains_one_card(trash, target, saved, remaining):
    strategy = EnhancedStrategy()
    strategy.trash_priority = [PriorityRule(trash)]
    strategy.gain_priority = [PriorityRule("Copper")]
    strategy.free_gain_priority = [PriorityRule(target)]
    state, player = make_state(strategy, names=("Copper", target))
    player.hand = [get_card(trash)]
    player.coin_tokens = saved
    before = inventory(state)

    get_card("Butcher").play_effect(state)

    assert [c.name for c in state.trash] == [trash]
    assert [c.name for c in player.discard] == [target]
    assert player.gained_cards_this_turn == [target]
    assert state.supply == {"Copper": 10, target: 9}
    assert player.coin_tokens == remaining
    assert (player.buys, player.coins) == (1, 0)
    assert inventory(state) == before


@pytest.mark.parametrize("hand", [[], ["Estate"]])
def test_butcher_keeps_both_coffers_when_skipping_trash(hand):
    state, player = make_state()
    player.hand = [get_card(name) for name in hand]
    player.coin_tokens = 1
    get_card("Butcher").play_effect(state)
    assert player.coin_tokens == 3
    assert not state.trash and not player.gained_cards_this_turn
    assert [c.name for c in player.hand] == hand


def test_butcher_uses_current_costs_and_exposed_supply_after_trashing():
    class InspectGain(EnhancedStrategy):
        def choose_free_gain(self, state, player, choices, context):
            assert context.source == "Butcher"
            assert context.sacrificed is state.trash[-1]
            assert context.destination == "discard"
            assert not context.hand
            assert {c.name for c in choices} == {"Smithy"}
            return choices[0]

    player_strategy = InspectGain()
    player_strategy.trash_priority = [PriorityRule("Copper")]
    state, player = make_state(
        player_strategy, names=("Smithy", "Laboratory", "Alchemist", "Engineer", "Silver")
    )
    state.supply["Silver"] = 0
    player.hand = [get_card("Copper")]
    player.cost_reduction = 2
    get_card("Butcher").play_effect(state)
    assert player.gained_cards_this_turn == ["Smithy"]
    assert player.coin_tokens == 0


def test_throne_room_gives_two_separate_butcher_plays():
    strategy = EnhancedStrategy()
    strategy.action_priority = [PriorityRule("Butcher")]
    strategy.trash_priority = [PriorityRule("Gold"), PriorityRule("Estate")]
    strategy.free_gain_priority = [PriorityRule("Province"), PriorityRule("Silver")]
    state, player = make_state(strategy, names=("Province", "Silver"))
    player.hand = [get_card(name) for name in ("Butcher", "Gold", "Estate")]
    before = inventory(state)
    get_card("Throne Room").play_effect(state)
    assert player.gained_cards_this_turn == ["Province", "Silver"]
    assert player.coin_tokens == 1
    assert inventory(state) == before
