from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI


def make_state(ai: DummyAI) -> tuple[GameState, PlayerState]:
    player = PlayerState(ai)
    state = GameState(players=[player])
    state.log_callback = lambda *args, **kwargs: None
    state.supply = {}
    return state, player


def test_farmers_market_adds_token_before_awarding_coins():
    state, player = make_state(DummyAI())
    market = get_card("Farmers' Market")
    for tokens in range(1, 5):
        before = player.coins
        market.on_play(state)
        assert player.coins == before + tokens
        assert state.farmers_market_pile_tokens == tokens
        assert market not in state.trash


def test_farmers_market_takes_all_tokens_and_trashes_without_adding_another():
    state, player = make_state(DummyAI())
    market = get_card("Farmers' Market")
    state.farmers_market_pile_tokens = 4
    player.in_play = [market]
    market.on_play(state)
    assert player.vp_tokens == 4
    assert player.coins == 0
    assert player.buys == 2
    assert market not in player.in_play
    assert state.trash == [market]
    assert state.farmers_market_pile_tokens == 0
