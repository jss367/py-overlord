"""Play the guide's hands through the actual Action, Treasure and Buy phases."""

from collections import Counter

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.cards.registry import get_card
from dominion.events.menagerie_events import Gamble
from dominion.game.game_state import GameState
from dominion.strategy.strategies.bounty_hunter_displace import (
    create_bounty_hunter_displace,
)
from dominion.ways.sheep import WayOfTheSheep
from scripts.compare_displace_animal_fair import BOARD, record_turn
from tests.utils import DummyAI


def hand(*names, provinces=6):
    state = GameState(players=[])
    state.initialize_game(
        [GeneticAI(create_bounty_hunter_displace()), DummyAI()],
        [get_card(n) for n in BOARD.kingdom_cards],
        ways=[WayOfTheSheep()],
        events=[Gamble()],
    )
    player = state.current_player
    player.hand = [get_card(n) for n in names]
    player.deck.clear()
    player.discard.clear()
    player.turns_taken = 7
    state.phase = "action"
    state.supply["Province"] = provinces
    return state, player


def finish_buys(state):
    state.handle_action_phase()
    state.handle_treasure_phase()
    state.handle_buy_phase()


@pytest.mark.parametrize(
    "money,expected",
    [(2, "Supplies"), (3, "Supplies"), (4, "Bounty Hunter"), (5, "Bounty Hunter")],
)
def test_opening(money, expected):
    state, player = hand(*(["Copper"] * money + ["Estate"] * (5 - money)))
    player.turns_taken = 1
    finish_buys(state)
    assert player.bought_this_turn == [expected]


def test_supplies_makes_wayfarer_affordable_and_leaves_the_horse_on_top():
    state, player = hand("Supplies", "Copper", "Copper", "Estate", "Estate")
    player.discard = [get_card("Bounty Hunter")]
    finish_buys(state)
    assert player.bought_this_turn == ["Wayfarer"]
    assert player.deck[-1].name == "Horse"


def test_displace_full_price_wayfarer_then_spend_eight_on_another_province():
    state, player = hand("Displace", "Wayfarer", "Gold", "Gold", "Silver")
    finish_buys(state)
    assert [c.name for c in player.exile] == ["Wayfarer"]
    assert player.gained_cards_this_turn == ["Province", "Province"]
    assert player.bought_this_turn == ["Province"]
    stats = Counter()
    record_turn(stats, player)
    assert stats["multiple_provinces"] == 1 and stats["two_purchases"] == 0


def test_exile_gold_with_eight_remaining():
    state, player = hand(
        "Displace", "Gold", "Gold", "Gold", "Silver", "Silver", "Copper"
    )
    finish_buys(state)
    assert player.exile[0].name == "Gold"
    assert player.gained_cards_this_turn == ["Province", "Province"]


def test_keep_gold_with_six_money_and_an_early_sheep_purchase():
    state, player = hand("Displace", "Gold", "Silver", "Copper", "Estate")
    finish_buys(state)
    assert not player.exile
    assert player.bought_this_turn == ["Province"]


def test_displace_then_take_duchy_using_updated_pile_count():
    state, player = hand(
        "Displace", "Wayfarer", "Gold", "Silver", "Estate", provinces=5
    )
    finish_buys(state)
    assert player.gained_cards_this_turn == ["Province", "Duchy"]
    assert player.bought_this_turn == ["Duchy"]


def test_camel_train_as_sheep_retrieves_an_extra_gold():
    state, player = hand("Copper", "Copper", "Copper", "Copper")
    state.gain_from_supply(player, "Camel Train", destination="hand")
    player.discard = [get_card("Bounty Hunter")]
    assert player.exile[0].name == "Gold"
    finish_buys(state)
    assert not player.exile
    assert [c.name for c in player.discard].count("Gold") == 2


def test_horse_can_secure_eight_and_stay_in_the_deck():
    state, player = hand("Horse", "Gold", "Silver", "Copper", "Estate")
    finish_buys(state)
    assert player.bought_this_turn == ["Province"]
    assert player.in_play[0].name == "Horse"


def test_gamble_on_seven_can_pay_for_province_in_the_same_phase():
    state, player = hand("Gold", "Silver", "Silver", "Estate", "Estate")
    player.deck = [get_card("Gold")]
    finish_buys(state)
    assert player.bought_this_turn == ["Gamble", "Province"]
    stats = Counter()
    record_turn(stats, player)
    assert not stats["extra_card_bought"]


def test_gaining_province_keeps_previously_exiled_points_out_of_the_deck():
    state, player = hand("Bounty Hunter", "Province", "Gold", "Silver", "Estate")
    finish_buys(state)
    assert player.exile[0].name == "Province"
    assert player.bought_this_turn == ["Province"]
    assert player.get_victory_points() == 13
