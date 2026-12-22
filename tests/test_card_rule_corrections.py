"""Check setup, event timing and card movement beyond the one-card examples."""

import pytest

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI, TrashFirstAI


def test_paddock_exhausts_a_finite_non_supply_pile():
    state = GameState(players=[])
    state.initialize_game([DummyAI(), DummyAI()], [get_card("Paddock")])
    player = state.current_player
    assert state.supply["Horse"] == 30
    assert "Horse" in state.non_supply_pile_names
    state.supply["Horse"] = 1
    state.supply["Estate"] = 0
    before = player.actions

    for _ in range(2):
        get_card("Paddock").on_play(state)

    assert player.count("Horse") == 1
    assert state.supply["Horse"] == 0
    assert player.actions == before + 2


def test_each_sauna_allows_one_trash_per_silver_until_cleanup():
    player = PlayerState(TrashFirstAI())
    state = GameState([player])
    player.deck = [get_card("Estate") for _ in range(10)]
    player.hand = [get_card("Copper"), get_card("Copper")]
    sauna = get_card("Sauna")
    sauna.on_play(state)
    sauna.on_play(state)
    assert not state.trash
    get_card("Silver").on_play(state)
    assert [c.name for c in state.trash] == ["Copper", "Copper"]
    get_card("Silver").on_play(state)
    assert len(state.trash) == 4

    state.handle_cleanup_phase()
    get_card("Silver").on_play(state)
    assert len(state.trash) == 4


@pytest.mark.parametrize("owner_index", [0, 1])
def test_stowaway_reacts_to_any_duration_gain_and_draws_only_for_owner(owner_index):
    state = GameState([PlayerState(DummyAI()), PlayerState(DummyAI())])
    owner = state.players[owner_index]
    stowaway = get_card("Stowaway")
    owner.hand = [stowaway]
    owner.deck = [get_card("Copper"), get_card("Silver")]

    state.gain_card(state.current_player, get_card("Estate"))
    assert owner.hand == [stowaway]
    state.gain_card(state.current_player, get_card("Wharf"))
    assert not owner.hand
    assert owner.duration == [stowaway]
    assert state.current_player_index == 0

    state.current_player_index = owner_index
    state.do_duration_phase()
    assert [card.name for card in owner.hand] == ["Silver", "Copper"]
    assert not owner.duration


@pytest.mark.parametrize("pay_with_action", [False, True])
def test_gaining_siren_trashes_the_action_or_the_gain(pay_with_action):
    player = PlayerState(TrashFirstAI())
    state = GameState([player])
    siren = get_card("Siren")
    village = get_card("Village")
    player.hand = [get_card("Estate")]
    if pay_with_action:
        player.hand.append(village)

    state.gain_card(player, siren)
    assert state.trash == [village if pay_with_action else siren]
    assert player.discard == ([siren] if pay_with_action else [])
    assert [card.name for card in player.hand] == ["Estate"]


@pytest.mark.parametrize("trigger", ["play", "buy", "gain"])
def test_noble_brigand_raids_each_opponent_on_play_and_buy_only(trigger):
    attacker, first, second, third = [PlayerState(DummyAI()) for _ in range(4)]
    state = GameState(
        [attacker, first, second, third], supply={"Copper": 10, "Noble Brigand": 10}
    )
    gold, silver = get_card("Gold"), get_card("Silver")
    first.deck = [gold, get_card("Copper")]
    second.deck = [get_card("Estate"), silver]
    third.deck = [get_card("Estate"), get_card("Estate")]
    brigand = get_card("Noble Brigand")

    if trigger == "gain":
        state.gain_card(attacker, brigand)
        assert attacker.discard == [brigand]
        assert all(len(p.deck) == 2 for p in (first, second, third))
        return
    if trigger == "buy":
        state.phase = "buy"
        attacker.coins = 4
        state._commit_buy(attacker, brigand)
        assert brigand in attacker.discard
    else:
        brigand.on_play(state)

    assert gold in attacker.discard and silver in attacker.discard
    assert not state.trash
    assert [c.name for c in first.discard] == ["Copper"]
    assert [c.name for c in second.discard] == ["Estate"]
    assert [c.name for c in third.discard] == ["Estate", "Estate", "Copper"]
    assert state.supply["Copper"] == 9


def test_footpad_rule_survives_black_market_purchase_but_resets_between_games():
    player = PlayerState(DummyAI())
    state = GameState([player, PlayerState(DummyAI())])
    state.setup_supply([get_card("Black Market")])
    state.black_market_deck.remove("Footpad")
    state.phase = "action"
    player.deck = [get_card("Copper"), get_card("Gold")]
    state.gain_card(player, get_card("Silver"))
    assert [c.name for c in player.hand] == ["Gold"]

    state.setup_supply([get_card("Village")])
    state.gain_card(player, get_card("Silver"))
    assert [c.name for c in player.hand] == ["Gold"]


@pytest.mark.parametrize("owner_index", [0, 1])
def test_mapmaker_can_react_to_any_victory_gain_or_decline(owner_index):
    state = GameState([PlayerState(DummyAI()), PlayerState(DummyAI())])
    owner = state.players[owner_index]
    mapmaker = get_card("Mapmaker")
    owner.hand = [mapmaker]
    owner.deck = [get_card(n) for n in ("Estate", "Copper", "Gold", "Silver")]
    state.gain_card(state.current_player, get_card("Village"))
    assert owner.hand == [mapmaker]
    owner.ai.should_play_mapmaker = lambda *args: False
    state.gain_card(state.current_player, get_card("Estate"))
    assert owner.hand == [mapmaker]
    owner.ai.should_play_mapmaker = lambda *args: True
    state.gain_card(state.current_player, get_card("Duchy"))
    assert mapmaker in owner.in_play
    assert {c.name for c in owner.hand} == {"Gold", "Silver"}
    assert not owner.deck
    assert state.current_player_index == 0


def test_mint_can_copy_a_duration_treasure_or_pass():
    player = PlayerState(DummyAI())
    state = GameState([player], supply={"Rope": 10})
    rope = get_card("Rope")
    player.hand = [rope]
    get_card("Mint").on_play(state)
    assert state.supply["Rope"] == 10
    player.ai.choose_treasure = lambda state, choices: choices[0]
    get_card("Mint").on_play(state)
    assert player.hand == [rope]
    assert [c.name for c in player.discard] == ["Rope"]
    assert state.supply["Rope"] == 9


def test_temple_trashes_at_most_three_different_names_and_banks_one_point():
    player = PlayerState(TrashFirstAI())
    state = GameState([player])
    player.hand = [
        get_card(name) for name in ("Copper", "Copper", "Estate", "Silver", "Gold")
    ]
    state.temple_pile_tokens = 2
    get_card("Temple").on_play(state)
    assert [c.name for c in state.trash] == ["Copper", "Estate", "Silver"]
    assert [c.name for c in player.hand] == ["Copper", "Gold"]
    assert player.vp_tokens == 1
    assert state.temple_pile_tokens == 3

    state.gain_card(player, get_card("Temple"))
    assert player.vp_tokens == 4
    assert state.temple_pile_tokens == 0


def test_champion_only_bonuses_actions_started_after_it_was_played():
    player = PlayerState(DummyAI())
    state = GameState([player])
    player.actions = 0
    get_card("Champion").on_play(state)
    assert player.actions == 1
    get_card("Champion").on_play(state)
    assert player.actions == 3
    get_card("Smithy").on_play(state)
    assert player.actions == 5


def test_gatekeeper_delayed_coins_do_not_trigger_harbor_village():
    player = PlayerState(DummyAI())
    state = GameState([player, PlayerState(DummyAI())])
    player.hand = [get_card("Harbor Village"), get_card("Gatekeeper")]
    for action in list(player.hand):
        state.play_action_from_hand_indirectly(player, action)
    assert player.coins == 0
    assert not player.harbor_village_pending

    state.do_duration_phase()
    assert player.coins == 3
