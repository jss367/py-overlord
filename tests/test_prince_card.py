"""Prince plays its targets while they remain set aside and owned."""

import copy

import pytest

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI


def setup(*targets):
    player = PlayerState(DummyAI())
    state = GameState([player, PlayerState(DummyAI())])
    state.log_callback = lambda *_: None
    prince = get_card("Prince")
    player.in_play = [prince]
    player.hand = [get_card(name) for name in targets]
    return state, player, prince


def test_prince_menu_checks_types_and_live_cost_including_potion_and_debt():
    state, player, prince = setup(
        "Laboratory",
        "Band of Misfits",
        "Caravan",
        "University",
        "Engineer",
        "Gold",
        "Estate",
    )
    player.cost_reduction = 1
    player.inherited_action_name = "Village"
    seen = []
    player.ai.choose_prince_target = lambda s, p, cs: seen.extend(cs) or cs[0]
    lab = player.hand[0]
    prince.on_play(state)
    assert seen == [lab, None]
    assert lab not in player.hand
    assert player.count("Laboratory") == 1


@pytest.mark.parametrize("pick", [None, "Village"])
def test_prince_may_decline_and_rejects_a_different_instance(pick):
    state, player, prince = setup("Village")
    player.ai.choose_prince_target = lambda *_: get_card(pick) if pick else None
    prince.on_play(state)
    assert not player.duration
    assert len(player.hand) == 1
    state.handle_cleanup_phase()
    assert prince not in player.in_play


def test_repeated_prince_owns_and_replays_every_target_once_per_turn():
    state, player, prince = setup("Village", "Smithy")
    village, smithy = player.hand
    player.hand.insert(0, prince)
    throne = get_card("Throne Room")
    player.in_play = [throne]
    player.deck = [get_card("Copper") for _ in range(24)]
    throne.on_play(state)
    assert player.count("Village") == player.count("Smithy") == 1
    for _ in range(2):
        state.handle_cleanup_phase()
        assert set(player.in_play) == {prince, throne}
        state.handle_cleanup_phase()
        state.handle_start_phase()
        assert len(player.hand) == 9
        assert player.actions == 3
        assert player.actions_this_turn == 2
        assert player.count("Village") == player.count("Smithy") == 1
        assert village not in player.in_play and smithy not in player.in_play


def test_set_aside_island_counts_for_scoring_and_cannot_move_itself():
    state, player, prince = setup("Island")
    island = player.hand[0]
    prince.on_play(state)
    assert player.get_victory_points() == 2
    state.do_duration_phase()
    assert not player.island_mat
    assert island in player.all_cards()
    clone = copy.deepcopy(state)
    clone.do_duration_phase()
    assert clone.current_player.get_victory_points() == 2
    assert clone.current_player.count("Island") == 1
    assert not clone.current_player.island_mat


@pytest.mark.parametrize(
    "name", ["Horse", "Madman", "Experiment", "Wish", "Mining Village"]
)
def test_replaying_stored_card_cannot_return_or_trash_it(name):
    state, player, prince = setup(name)
    state.supply = {name: 1, "Gold": 10}
    player.ai.should_trash_mining_village = lambda *_: True
    prince.on_play(state)
    player.hand = [get_card("Duchy")]
    player.deck = [get_card("Copper") for _ in range(5)]
    state.do_duration_phase()
    assert state.supply == {name: 1, "Gold": 10}
    assert player.count(name) == 1
    assert not state.trash and not player.coins
    assert len(player.hand) == {"Horse": 3, "Experiment": 3, "Mining Village": 2}.get(
        name, 1
    )


def test_princed_treasure_map_cannot_trash_itself_to_gain_four_golds():
    state, player, prince = setup("Treasure Map", "Treasure Map")
    state.supply = {"Gold": 5}
    prince.on_play(state)
    state.do_duration_phase()
    assert [c.name for c in state.trash] == ["Treasure Map"]
    assert player.count("Treasure Map") == 1
    assert player.count("Gold") == 0
