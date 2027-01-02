"""Hands for the Library sequencing study."""

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from scripts.search_library_hands import HandPlayer
from scripts.search_patrol_mill import CARDS, Plan
from scripts.search_library_bridge import PATROL


def turn(hand, draws, settings=(1, 1, 1, 1, 1)):
    state = GameState(players=[], supply={})
    state.initialize_game(
        [HandPlayer(settings), Plan(PATROL)], [get_card(c) for c in CARDS]
    )
    state.handle_start_phase()
    player = state.current_player
    player.hand = [get_card(c) for c in hand]
    player.deck = [get_card(c) for c in reversed(draws)]
    player.discard = []
    return state


def test_mill_discards_stranded_bridge_and_estate_before_library():
    state = turn(
        ["Mill", "Library", "Bridge", "Estate", "Copper"],
        ["Silver", "Shanty Town"] + ["Gold"] * 5,
    )
    state.handle_action_phase()
    p = state.current_player
    assert p.coins == 2
    assert p.ai.stats["small"] == 1
    assert [c.name for c in p.hand] == ["Copper", "Silver"] + ["Gold"] * 5


def test_save_final_shanty_for_draw():
    state = turn(["Shanty Town", "Shanty Town", "Bridge"], ["Gold", "Silver"])
    state.handle_action_phase()
    assert [c.name for c in state.current_player.hand] == ["Gold", "Silver"]


def test_shanty_town_provides_slot_for_bridge():
    state = turn(
        ["Mill", "Shanty Town", "Library", "Bridge", "Estate"],
        ["Copper"] + ["Silver"] * 7,
    )
    state.handle_action_phase()
    p = state.current_player
    assert p.coins == 3
    assert p.cost_reduction == 1
    assert len(p.hand) == 7


def test_preserve_bridge_for_guaranteed_province():
    state = turn(
        ["Mill", "Library", "Bridge", "Gold", "Gold"],
        ["Estate"],
        (3, 1, 1, 0, 1),
    )
    state.handle_action_phase()
    assert state.current_player.cost_reduction == 1
    state.handle_treasure_phase()
    state.handle_buy_phase()
    assert state.supply["Province"] == 7


def test_library_skips_bridge_beyond_action_budget():
    state = turn(
        ["Shanty Town", "Library"],
        ["Bridge", "Bridge"] + ["Silver"] * 6,
    )
    state.handle_action_phase()
    assert [c.name for c in state.current_player.hand] == ["Silver"] * 6
