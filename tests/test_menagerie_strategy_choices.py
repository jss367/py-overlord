"""Exercise the board's optional plays and live gain costs through GeneticAI."""

from dominion.ai.genetic_ai import GeneticAI
from dominion.cards.registry import get_card
from dominion.events.menagerie_events import Gamble
from dominion.game.game_state import GameState
from dominion.strategy.enhanced_strategy import EnhancedStrategy
from dominion.ways.sheep import WayOfTheSheep
from tests.utils import DummyAI


def setup_game():
    strategy = EnhancedStrategy()
    state = GameState(players=[])
    state.initialize_game(
        [GeneticAI(strategy), DummyAI()],
        [
            get_card(name)
            for name in (
                "Supplies",
                "Wayfarer",
                "Hunting Lodge",
                "Displace",
                "Falconer",
            )
        ],
        events=[Gamble()],
        ways=[WayOfTheSheep()],
    )
    player = state.current_player
    player.deck.clear()
    player.hand.clear()
    player.discard.clear()
    return state, player, strategy


def test_gamble_refunds_buy_and_can_play_a_horse_as_sheep():
    state, player, strategy = setup_game()
    strategy.choose_way = lambda state, player, card, ways: ways[0]
    horse = get_card("Horse")
    player.deck = [horse]
    state.phase = "buy"
    player.coins = 2
    player.actions = 0
    state._commit_buy(player, Gamble())
    assert player.buys == 1 and player.coins == 2
    assert player.actions == 0 and player.actions_this_turn == 1
    assert player.in_play == [horse]


def test_gamble_treasure_decline_victory_and_empty_deck():
    state, player, strategy = setup_game()
    player.deck = [get_card("Estate"), get_card("Gold")]
    Gamble().on_buy(state, player)
    assert player.coins == 3
    Gamble().on_buy(state, player)
    assert [c.name for c in player.discard] == ["Estate"]
    strategy.should_play_gamble_card = lambda *args: False
    player.deck = [get_card("Silver")]
    Gamble().on_buy(state, player)
    assert [c.name for c in player.discard] == ["Estate", "Silver"]
    assert player.coins == 3
    player.discard.clear()
    Gamble().on_buy(state, player)
    assert player.buys == 5


def test_wayfarer_tracks_the_last_other_gain_across_players_until_cleanup():
    state, player, _ = setup_game()
    state.gain_from_supply(player, "Gold")
    state.gain_from_supply(state.players[1], "Silver")
    state.gain_from_supply(player, "Wayfarer")
    assert state.get_card_cost(player, get_card("Wayfarer")) == 3
    state.handle_cleanup_phase()
    assert state.get_card_cost(state.current_player, get_card("Wayfarer")) == 6


def test_falconer_can_take_discounted_wayfarer_to_hand():
    state, player, strategy = setup_game()
    state.gain_from_supply(player, "Silver")

    def take_wayfarer(state, player, choices, context):
        assert (context.source, context.destination) == ("Falconer", "hand")
        return next(c for c in choices if c.name == "Wayfarer")

    strategy.choose_free_gain = take_wayfarer
    get_card("Falconer").play_effect(state)
    assert [c.name for c in player.hand] == ["Wayfarer"]


def test_displace_respects_sacrifice_and_destination_independently_of_purchases():
    state, player, strategy = setup_game()
    player.hand = [get_card("Copper"), get_card("Gold")]
    strategy.choose_displace_exile = lambda state, player, choices: choices[1]

    def take_province(state, player, choices, context):
        assert (context.source, context.destination) == ("Displace", "discard")
        assert context.sacrificed is player.exile[-1]
        return next(c for c in choices if c.name == "Province")

    strategy.choose_free_gain = take_province
    get_card("Displace").play_effect(state)
    assert [c.name for c in player.exile] == ["Gold"]
    assert [c.name for c in player.discard] == ["Province"]
    assert player.buys == 1 and state.supply["Province"] == 7


def test_may_keep_a_lodge_hand_and_decline_wayfarer_silver():
    state, player, strategy = setup_game()
    player.hand = [get_card("Displace"), get_card("Gold")]
    player.deck = [get_card("Copper") for _ in range(8)]
    strategy.should_discard_for_hunting_lodge = lambda *args: False
    strategy.should_gain_silver_for_wayfarer = lambda *args: False
    get_card("Hunting Lodge").on_play(state)
    get_card("Wayfarer").on_play(state)
    assert len(player.hand) == 6
    assert not player.discard and not player.gained_cards_this_turn


def test_camel_train_can_target_supplies_but_not_the_horse_pile():
    state, player, strategy = setup_game()

    def take_supplies(state, player, choices):
        assert not any(c.name == "Horse" or c.is_victory for c in choices)
        return next(c for c in choices if c.name == "Supplies")

    strategy.choose_camel_train_exile = take_supplies
    get_card("Camel Train").play_effect(state)
    assert [c.name for c in player.exile] == ["Supplies"]
    assert state.supply["Supplies"] == 9


def test_an_empty_horse_pile_does_not_enable_animal_fair():
    state, player, _ = setup_game()
    state.supply["Horse"] = 0
    get_card("Animal Fair").on_play(state)
    assert player.buys == 1
    state.supply["Supplies"] = 0
    get_card("Animal Fair").on_play(state)
    assert player.buys == 2
