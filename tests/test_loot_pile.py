"""All Loot sources share a finite non-Supply pile."""

from collections import Counter
import copy

import pytest

from dominion.cards.plunder import LOOT_CARD_NAMES
from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI


def test_shared_loot_setup_depletion_and_new_game():
    state = GameState([])
    state.initialize_game([DummyAI(), DummyAI()], [get_card("Sack of Loot")])
    assert len(state.loot_pile) == len(set(state.loot_pile)) == 30
    assert Counter(c.name for c in state.loot_pile) == {n: 2 for n in LOOT_CARD_NAMES}
    assert not set(state.supply).intersection(LOOT_CARD_NAMES)
    expected = list(reversed(state.loot_pile))
    for i, card in enumerate(expected):
        player = state.players[i % 2]
        assert state.gain_loot(player) is card
        assert card in player.discard
    prior = [list(p.gained_cards_this_turn) for p in state.players]
    get_event("Looting").on_buy(state, state.current_player)
    assert prior == [p.gained_cards_this_turn for p in state.players]
    assert not state.loot_pile and not state.empty_piles
    state.initialize_game([DummyAI()], [], events=[get_event("Looting")])
    assert len(state.loot_pile) == 30 and not set(expected).intersection(
        state.loot_pile
    )


def test_wealthy_village_jewelled_egg_pickaxe_and_looting_draw_from_one_pile():
    p = PlayerState(DummyAI())
    state = GameState([p], supply={"Wealthy Village": 2})
    shield, hammer, scroll = map(get_card, ["Shield", "Hammer", "Spell Scroll"])
    p.in_play = [get_card(n) for n in ("Copper", "Silver", "Gold")]
    state.loot_pile = [scroll, hammer, shield]
    state.gain_from_supply(p, "Wealthy Village")
    assert shield in p.discard
    state.trash_card(p, get_card("Jewelled Egg"))
    assert hammer in p.discard
    p.hand = [get_card("Silver")]
    get_card("Pickaxe").on_play(state)
    assert p.hand == [scroll] and not state.loot_pile
    get_event("Looting").on_buy(state, p)
    get_card("Sack of Loot").on_play(state)
    assert p.gained_cards_this_turn == [
        "Wealthy Village",
        "Shield",
        "Hammer",
        "Spell Scroll",
    ]


@pytest.mark.parametrize("exchange", ["Trader", "Changeling"])
def test_returned_loot_goes_back_on_top_and_cloned_draws_are_independent(exchange):
    p = PlayerState(DummyAI())
    state = GameState([p], supply={"Changeling": 3, "Silver": 4})
    hammer, shield = get_card("Hammer"), get_card("Shield")
    state.loot_pile = [hammer, shield]
    p.hand = [get_card("Trader")]
    p.ai.should_reveal_trader = lambda *args, **kwargs: exchange == "Trader"
    p.ai.should_exchange_changeling = lambda *args: exchange == "Changeling"
    result = state.gain_loot(p)
    assert result.name == ("Silver" if exchange == "Trader" else "Changeling")
    assert state.loot_pile == [hammer, shield] and not p.count("Shield")
    p.hand.clear()
    p.ai.should_exchange_changeling = lambda *args: False
    clone = copy.deepcopy(state)
    assert (
        clone.gain_loot(clone.current_player).name == "Shield"
        and len(clone.loot_pile) == 1
    )
    assert state.gain_loot(p, to_hand=True) is shield
    assert shield in p.hand and p.count("Shield") == 1 and state.loot_pile == [hammer]


def test_panic_returns_loot_and_black_market_never_deals_it():
    state = GameState([])
    state.initialize_game([DummyAI()], [get_card("Black Market")])
    assert not set(state.black_market_deck).intersection(LOOT_CARD_NAMES)
    p = state.current_player
    shield = get_card("Shield")
    state.loot_pile = []
    p.in_play.append(shield)
    p.panic_active = True
    state.handle_cleanup_phase()
    assert state.loot_pile == [shield] and not p.count("Shield")
    assert "Shield" not in state.supply


def test_invasion_does_not_play_the_replacement_after_exchange():
    p = PlayerState(DummyAI())
    state = GameState([p], supply={"Silver": 3})
    shield = get_card("Shield")
    state.loot_pile = [shield]
    p.hand = [get_card("Trader")]
    p.ai.should_reveal_trader = lambda *args, **kwargs: True
    get_event("Invasion").on_buy(state, p)
    assert state.loot_pile == [shield]
    assert not p.in_play and not p.coins
    assert [c.name for c in p.discard] == ["Silver"]


def test_search_sees_only_supply_piles_and_cutthroat_cannot_create_more_loot():
    owner, other = PlayerState(DummyAI()), PlayerState(DummyAI())
    state = GameState([owner, other], supply={"Gold": 2})
    state.loot_pile = [get_card("Shield")]
    search, cut = get_card("Search"), get_card("Cutthroat")
    owner.in_play = [search, cut]
    search.on_play(state)
    cut.on_play(state)
    state.gain_loot(other)
    assert owner.duration == [search] and not owner.gained_cards_this_turn
    assert state.empty_piles == 0
    state.gain_from_supply(other, "Gold")
    state.gain_from_supply(other, "Gold")
    assert (
        state.trash == [search]
        and not state.loot_pile
        and not owner.gained_cards_this_turn
    )


def test_failed_foray_and_declined_peril_leave_the_loot_pile_untouched():
    p = PlayerState(DummyAI())
    state = GameState([p])
    shield = get_card("Shield")
    state.loot_pile = [shield]
    p.hand = [get_card("Copper"), get_card("Copper"), get_card("Silver")]
    get_event("Foray").on_buy(state, p)
    assert not p.hand and len(p.discard) == 3
    p.hand = [get_card("Village")]
    p.ai.choose_peril_action = lambda *_: None
    get_event("Peril").on_buy(state, p)
    assert not state.trash and len(p.hand) == 1
    assert state.loot_pile == [shield] and not p.gained_cards_this_turn
