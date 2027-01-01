"""Check the Library player's refill and discounted Province buys."""

import pytest

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from scripts.search_early_doubles import Engine
from scripts.search_library_bridge import CARDS, PATROL, LibraryBridge, Plan


def setup_turn(hand, draws, strategy=LibraryBridge):
    game = GameState(players=[], supply={})
    engine = strategy("UMsRggBHBHRBHBHB", 12, 4, 1)
    game.initialize_game([engine, Plan(PATROL)], [get_card(c) for c in CARDS])
    game.play_turn()  # Start phase
    player = game.current_player
    player.hand = [get_card(c) for c in hand]
    player.deck = [get_card(c) for c in reversed(draws)]
    player.discard = []
    return game


@pytest.mark.parametrize("bridges,golds,expected", [(2, 3, 0), (2, 4, 2), (3, 4, 3)])
def test_library_bridge_province_buys(bridges, golds, expected):
    game = setup_turn(
        ["Shanty Town"] * bridges + ["Library"],
        ["Bridge"] * bridges + ["Gold"] * golds,
    )
    game.handle_action_phase()
    game.handle_treasure_phase()
    assert game.current_player.cost_reduction == bridges
    game.handle_buy_phase()
    assert game.supply["Province"] == 8 - expected


def test_discard_coppers_before_library():
    game = setup_turn(
        ["Mill", "Copper", "Copper", "Shanty Town", "Library"],
        ["Silver"] * 7,
    )
    game.handle_action_phase()
    player = game.current_player
    assert player.coins == 2
    assert [c.name for c in player.hand] == ["Silver"] * 7


def test_secure_double_before_playing_library():
    game = setup_turn(
        [
            "Shanty Town",
            "Bridge",
            "Bridge",
            "Library",
            "Gold",
            "Gold",
            "Gold",
            "Copper",
        ],
        [],
        Engine,
    )
    game.handle_action_phase()
    assert game.current_player.cost_reduction == 2
    game.handle_treasure_phase()
    game.handle_buy_phase()
    assert game.supply["Province"] == 6


def test_library_skips_unplayable_actions_for_treasure():
    game = setup_turn(
        ["Shanty Town", "Bridge", "Library"],
        ["Upgrade", "Trading Post", "Library"] + ["Silver"] * 7,
        Engine,
    )
    game.current_player.ai.mode = 0
    game.handle_action_phase()
    assert [c.name for c in game.current_player.hand] == ["Silver"] * 7
