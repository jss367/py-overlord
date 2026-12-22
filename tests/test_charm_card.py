"""Charm's two modes, live gain menu and interaction with nested gains."""

import pytest

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI


def setup(*piles):
    player = PlayerState(DummyAI())
    state = GameState([player, PlayerState(DummyAI())], supply={n: 5 for n in piles})
    state.log_callback = lambda *_: None
    state.phase = "treasure"
    return state, player


def arm(state, player, copies=1):
    def wait(s, p, options):
        assert set(options) == {"coins", "next_gain"}
        return "next_gain"

    player.ai.choose_charm_option = wait
    charm = get_card("Charm")
    player.in_play.append(charm)
    for _ in range(copies):
        charm.on_play(state)
    assert (player.coins, player.buys, player.discard) == (0, 1, [])


def test_charm_money_includes_buy_and_no_future_gain():
    state, player = setup("Silver", "Village")
    get_card("Charm").on_play(state)
    assert (player.coins, player.buys) == (2, 2)
    assert not player.pending_charms
    state.gain_from_supply(player, "Village")
    assert player.gained_cards_this_turn == ["Village"]


@pytest.mark.parametrize("purchase", [True, False])
def test_charm_waits_for_first_own_gain_even_if_free(purchase):
    state, player = setup("Duchy", "Market", "Province")
    arm(state, player)
    state.gain_from_supply(state.players[1], "Market")
    assert player.pending_charms
    menus = []

    def pick(s, p, choices, context):
        assert p is player and s.current_player is p
        assert context.source == "Charm" and not context.mandatory
        assert context.previous_gain.name == "Market"
        menus.append([c.name for c in choices])
        return get_card("Duchy")

    player.ai.choose_free_gain = pick
    if purchase:
        state.phase = "buy"
        player.coins = 5
        state._commit_buy(player, get_card("Market"))
        assert (player.buys, player.coins) == (0, 0)
    else:
        state.gain_from_supply(player, "Market")
        assert (player.buys, player.coins) == (1, 0)
    assert player.gained_cards_this_turn == ["Market", "Duchy"]
    state.gain_from_supply(player, "Market")
    assert menus == [["Duchy"]]
    assert state.supply["Duchy"] == 4


def test_charm_reserves_each_play_before_nested_gains_and_refreshes_menu():
    state, player = setup("Village", "Silver", "Market Square")
    state.supply["Silver"] = 1
    arm(state, player, copies=2)
    menus = []

    def pick(s, p, choices, context):
        menus.append([c.name for c in choices])
        assert not player.pending_charms
        assert context.previous_gain.name == "Village"
        return choices[0]

    player.ai.choose_free_gain = pick
    state.gain_from_supply(player, "Village")
    assert menus == [["Silver", "Market Square"], ["Market Square"]]
    assert player.gained_cards_this_turn == ["Village", "Silver", "Market Square"]


@pytest.mark.parametrize("pick", [None, "Village", "Gold"])
def test_charm_can_decline_and_invalid_picks_do_not_force_or_postpone(pick):
    state, player = setup("Village", "Silver", "Gold")
    arm(state, player)
    player.ai.choose_free_gain = lambda *_: get_card(pick) if pick else None
    state.gain_from_supply(player, "Village")
    assert not player.pending_charms
    assert player.gained_cards_this_turn == ["Village"]


def test_charm_expires_without_a_gain_including_off_turn_plays():
    state, player = setup("Village", "Silver")
    arm(state, player)
    state.current_player_index = 1
    state.handle_cleanup_phase()
    assert not player.pending_charms


def test_charm_consumes_a_gain_with_no_legal_match():
    state, player = setup("Silver", "Gold")
    arm(state, player)
    state.gain_from_supply(player, "Silver")
    assert player.gained_cards_this_turn == ["Silver"]
    assert not player.pending_charms


@pytest.mark.parametrize(
    "original,piles,expected",
    [
        ("Overlord", ["Copper", "City Quarter", "Engineer"], ["City Quarter"]),
        ("Alchemist", ["Silver", "Familiar", "University"], ["Familiar"]),
        (
            "Silver",
            ["Familiar", "Horse", "Village", "Plunder", "Encampment"],
            ["Village"],
        ),
    ],
)
def test_charm_matches_every_cost_component_and_only_exposed_supply(
    original, piles, expected
):
    state, player = setup(original, *piles)
    state.non_supply_pile_names.add("Horse")
    arm(state, player)
    seen = []
    player.ai.choose_free_gain = lambda s, p, cs, ctx: seen.extend(c.name for c in cs)
    state.gain_from_supply(player, original)
    assert seen == expected


def test_charm_uses_current_cost_at_resolution():
    state, player = setup("Market", "Silver", "Duchy")
    arm(state, player)
    player.in_play.append(get_card("Quarry"))
    player.ai.choose_free_gain = lambda s, p, cs, ctx: cs[0]
    state.gain_from_supply(player, "Market")
    assert player.gained_cards_this_turn == ["Market", "Silver"]
