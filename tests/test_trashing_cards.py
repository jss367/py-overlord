from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from dominion.cards.registry import get_card
from tests.utils import TrashFirstAI


def play_action(state, player, card):
    """Helper to play an action card from hand."""
    player.hand.remove(card)
    player.in_play.append(card)
    card.on_play(state)


def test_expand_trashes_card_and_triggers_on_trash():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([get_card("Expand"), get_card("Village")])

    # Ensure deck has a card to draw when Rats is trashed
    player.deck = [get_card("Copper")]
    player.hand = [get_card("Expand"), get_card("Rats")]

    expand = player.hand[0]
    play_action(state, player, expand)

    # Rats should be trashed and its on_trash draws a card
    assert any(c.name == "Rats" for c in state.trash)
    assert len(player.hand) == 1  # drew back up to one card


def test_mint_on_gain_trashes_non_duration_treasures_in_play():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([get_card("Mint")])

    player.in_play = [get_card("Copper"), get_card("Silver")]
    mint = get_card("Mint")
    duration = get_card("Rope")
    player.in_play.append(duration)
    state.gain_card(player, mint)

    assert len(state.trash) == 2
    assert player.in_play == [duration]


def test_loan_trashes_first_treasure():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([])

    player.deck = [get_card("Silver"), get_card("Estate")]
    loan = get_card("Loan")
    player.hand = [loan]
    play_action(state, player, loan)

    assert any(c.name == "Silver" for c in state.trash)
    assert all(c.name != "Silver" for c in player.discard)



def test_forager_trashes_card():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([get_card("Forager")])

    player.deck = [get_card("Copper")]
    player.hand = [get_card("Forager"), get_card("Rats")]

    forager = player.hand[0]
    play_action(state, player, forager)

    assert any(c.name == "Rats" for c in state.trash)
    assert len(player.hand) == 1  # Rats drew a card on trash


def test_rats_gains_respect_supply():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([get_card("Rats")])

    player.deck = []
    player.discard = []
    player.in_play = []
    player.hand = [get_card("Rats")]

    rats_supply_before = state.supply["Rats"]
    play_action(state, player, player.hand[0])

    assert state.supply["Rats"] == rats_supply_before - 1
    assert player.count("Rats") == 2  # original copy plus the gained one

    other_ai = TrashFirstAI()
    other_player = PlayerState(other_ai)
    empty_state = GameState([other_player])
    empty_state.setup_supply([get_card("Rats")])
    empty_state.supply["Rats"] = 0

    other_player.deck = []
    other_player.discard = []
    other_player.in_play = []
    other_player.hand = [get_card("Rats")]

    play_action(empty_state, other_player, other_player.hand[0])

    assert empty_state.supply["Rats"] == 0
    assert other_player.count("Rats") == 1  # only the original copy remains


def test_rats_self_gain_can_use_ferryman_set_aside_pile():
    ai = TrashFirstAI()
    player = PlayerState(ai)
    state = GameState([player])
    state.setup_supply([get_card("Rats")])
    state.ferryman_card_name = "Rats"
    state.ferryman_pile_order = ["Rats"]
    state.non_supply_pile_names.add("Rats")

    player.deck = []
    player.discard = []
    player.in_play = []
    player.hand = [get_card("Rats")]

    rats_supply_before = state.supply["Rats"]
    play_action(state, player, player.hand[0])

    assert state.supply["Rats"] == rats_supply_before - 1
    assert any(card.name == "Rats" for card in player.discard)
    assert player.count("Rats") == 2
