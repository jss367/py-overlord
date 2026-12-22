"""Patron reacts to explicit reveals, including another player's Action phase."""

import pytest

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from tests.utils import DummyAI


def setup():
    state = GameState([PlayerState(DummyAI()), PlayerState(DummyAI())])
    state.phase = "action"
    return state, *state.players


@pytest.mark.parametrize(
    "phase", ["start", "action", "treasure", "buy", "night", "cleanup"]
)
def test_patron_reacts_per_card_only_in_action_phase(phase):
    state, player, _ = setup()
    state.phase = phase
    player.deck = [get_card("Patron"), get_card("Patron")]
    get_card("Border Guard").on_play(state)
    assert player.coin_tokens == (2 if phase in ("start", "action") else 0)


@pytest.mark.parametrize(
    "source",
    [
        "City Quarter",
        "Crossroads",
        "Magnate",
        "Menagerie",
        "Poor House",
        "Shanty Town",
        "Royal Blacksmith",
        "Hunting Party",
    ],
)
def test_revealing_entire_hand(source):
    state, player, _ = setup()
    player.hand = [get_card("Patron"), get_card("Patron")]
    get_card(source).on_play(state)
    assert player.coin_tokens == 2


@pytest.mark.parametrize(
    "source",
    [
        "Adventurer",
        "Advisor",
        "Apothecary",
        "Carnival",
        "Chariot Race",
        "Golem",
        "Harvest",
        "Ironmonger",
        "Loan",
        "Mystic",
        "Patrician",
        "Patrol",
        "Sage",
        "Scout",
        "Sea Chart",
        "Seer",
        "Vagrant",
        "Venture",
        "Wandering Minstrel",
        "Wishing Well",
    ],
)
def test_revealing_from_deck(source):
    state, player, _ = setup()
    action = get_card(source)
    player.deck = [get_card("Patron")] + [
        get_card("Copper") for _ in range(action.stats.cards)
    ]
    action.on_play(state)
    assert player.coin_tokens == 1


@pytest.mark.parametrize(
    "source",
    [
        "Bandit",
        "Cardinal",
        "Chariot Race",
        "Dame Molly",
        "Fortune Teller",
        "Oracle",
        "Pirate Ship",
        "Rabble",
        "Rogue",
        "Saboteur",
        "Spy",
        "Thief",
        "Tribute",
    ],
)
def test_opponent_reveals_get_the_coffer(source):
    state, player, other = setup()
    player.deck = [get_card("Copper") for _ in range(6)]
    other.deck = [get_card("Patron")]
    get_card(source).on_play(state)
    assert (player.coin_tokens, other.coin_tokens) == (0, 1)


@pytest.mark.parametrize("victory", [False, True])
def test_bureaucrat_only_reveals_whole_hand_when_there_is_no_victory(victory):
    state, _, other = setup()
    other.hand = [get_card("Patron")]
    if victory:
        other.hand.append(get_card("Estate"))
    get_card("Bureaucrat").on_play(state)
    assert other.coin_tokens == int(not victory)


def test_revealing_the_same_card_twice_counts_twice_and_discard_can_reveal():
    state, player, _ = setup()
    patron = get_card("Patron")
    player.hand = [patron]
    get_card("Courtier").on_play(state)
    get_card("Courtier").on_play(state)
    player.hand.remove(patron)
    player.discard = [patron]
    state.gain_card(player, get_card("Inn"), from_supply=False)
    assert player.coin_tokens == 3 and patron in player.deck


@pytest.mark.parametrize(
    "source", ["Smithy", "Sentry", "Vassal", "Lookout", "Navigator", "Cartographer"]
)
def test_looking_drawing_and_discarding_are_not_reveals(source):
    state, player, _ = setup()
    player.deck = [get_card("Patron") for _ in range(6)]
    get_card(source).on_play(state)
    assert not player.coin_tokens


def test_patron_revealed_by_black_market_pays_before_the_purchase_choice():
    state, player, _ = setup()
    state.black_market_deck = ["Patron", "Village"]
    seen = []

    def pass_on_purchase(s, owner, choices):
        seen.append(owner.coin_tokens)
        return None

    player.ai.choose_black_market_purchase = pass_on_purchase
    get_card("Black Market").on_play(state)
    assert seen == [1] and player.coin_tokens == 1
    assert not player.count("Patron")
    assert state.black_market_deck == ["Patron", "Village"]
