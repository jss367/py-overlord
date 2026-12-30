"""Card rules behind the Poor House kingdom with Shelters."""

import json
from pathlib import Path
import random

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.reporting.optimal_coverage import REMOVALS
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.enhanced_strategy import EnhancedStrategy
from dominion.strategy.strategies.poor_house_shelters import (
    PoorHouseShelters,
    create_graverobber_and_hunting_grounds,
    create_pillage_and_gold,
    create_poor_house_and_squire_engine,
)

BOARD = "boards/poor_house_shelters.txt"


def cards(*names):
    return [get_card(name) for name in names]


def make_state(**hooks):
    strategy = EnhancedStrategy()
    for name, hook in hooks.items():
        setattr(strategy, name, hook)
    state = GameState(players=[])
    state.initialize_game(
        [GeneticAI(strategy), GeneticAI(EnhancedStrategy())],
        cards(*load_board(BOARD).kingdom_cards),
        use_shelters=True,
    )
    player = state.current_player
    player.hand, player.deck, player.discard = [], [], []
    player.coins, player.actions, player.buys = 0, 1, 1
    return state, player


def play(state, player, name):
    card = get_card(name)
    player.in_play.append(card)
    card.on_play(state)
    return card


def test_poor_house_can_take_coins_made_earlier():
    state, player = make_state()
    player.coins = 3
    player.hand = cards(*["Copper"] * 6)
    play(state, player, "Poor House")
    assert player.coins == 1
    player.hand = cards(*["Copper"] * 9)
    play(state, player, "Poor House")
    assert player.coins == 0


def test_forager_pays_for_the_trash_with_an_empty_hand():
    state, player = make_state()
    state.trash = cards("Copper", "Copper", "Silver", "Squire")
    play(state, player, "Forager")
    assert player.coins == 2


@pytest.mark.parametrize("pick, coins", [("cart", 5), ("ruins", 5), ("none", 0)])
def test_death_cart_trash_is_optional(pick, coins):
    def choose(state, player, cart, actions):
        return {"cart": cart, "ruins": actions[0], "none": None}[pick]

    state, player = make_state(choose_card_to_trash_for_death_cart=choose)
    ruins = get_card("Survivors")
    player.hand = [ruins]
    cart = play(state, player, "Death Cart")
    assert player.coins == coins
    assert (cart in state.trash, ruins in state.trash) == (pick == "cart", pick == "ruins")


def test_hovel_reacts_to_a_duchy_gained_without_buying():
    state, player = make_state(
        choose_count_first_mode=lambda *_: "copper",
        choose_count_second_mode=lambda *_: "duchy",
    )
    hovel = get_card("Hovel")
    player.hand = [hovel]
    play(state, player, "Count")
    assert hovel in state.trash
    state.gain_card(player, get_card("Silver"))
    assert player.hand == []


def test_only_the_gaining_player_may_trash_hovel():
    state, player = make_state()
    other = state.players[1]
    other.hand = cards("Hovel")
    state.gain_card(player, get_card("Province"))
    assert [c.name for c in other.hand] == ["Hovel"]


def test_count_trashes_the_whole_hand_before_overgrown_estate_draws():
    state, player = make_state(
        choose_count_first_mode=lambda *_: "copper",
        choose_count_second_mode=lambda *_: "trash",
    )
    player.deck = cards("Gold")
    player.hand = cards("Overgrown Estate", "Copper", "Hovel")
    play(state, player, "Count")
    assert [c.name for c in player.hand] == ["Gold"]
    assert sorted(c.name for c in state.trash) == ["Copper", "Hovel", "Overgrown Estate"]


def test_graverobber_cannot_gain_spoils():
    offered = []

    def choose(state, player, choices, mode):
        offered.extend(c.name for c in choices)
        return next(c for c in choices if c.name == "Province")

    state, player = make_state(
        choose_graverobber_mode=lambda *_: "upgrade",
        choose_card_to_trash_for_graverobber=lambda state, player, choices: choices[0],
        choose_card_to_gain_with_graverobber=choose,
    )
    player.hand = cards("Count")
    play(state, player, "Graverobber")
    assert "Spoils" not in offered
    assert [c.name for c in player.discard] == ["Province"]


def test_altar_trash_is_mandatory():
    state, player = make_state(choose_card_to_trash_for_altar=lambda *_: None)
    player.hand = cards("Gold")
    play(state, player, "Altar")
    assert [c.name for c in state.trash] == ["Gold"]


def test_pillage_leaves_a_province_in_hand():
    state, player = make_state()
    state.players[1].hand = cards("Province", "Silver", "Copper", "Copper", "Estate")
    play(state, player, "Pillage")
    assert [c.name for c in state.players[1].discard] == ["Silver"]


def test_board_file_turns_shelters_on(tmp_path):
    board = load_board(BOARD)
    assert board.shelters
    assert StrategyBattle(board_config=board).use_shelters
    path = tmp_path / "board.txt"
    path.write_text("Village\nShelters: maybe\n")
    with pytest.raises(ValueError, match="yes or no"):
        load_board(path)


def set_up(factory, hand, *, turn=1, coins=0, actions=1, buys=1):
    state = GameState(players=[])
    state.initialize_game(
        [GeneticAI(factory()), GeneticAI(create_pillage_and_gold())],
        cards(*load_board(BOARD).kingdom_cards),
        use_shelters=True,
    )
    player = state.current_player
    player.hand = cards(*hand)
    player.coins, player.actions, player.buys = coins, actions, buys
    state.turn_number = turn
    state.phase = "action"
    return state, player


def pick_action(state, player):
    state._choosing_main_action_phase = True
    choices = [c for c in player.hand if state.is_action(c)] + [None]
    picked = player.ai.choose_action(state, choices)
    return picked and picked.name


def test_engine_opens_with_foragers_and_waits_for_provinces():
    names = ["Forager", "Poor House", "Squire", "Hunting Grounds", "Province"]
    for turn, coins, expected in ((1, 4, "Forager"), (6, 8, "Hunting Grounds"), (9, 8, "Province")):
        state, player = set_up(create_poor_house_and_squire_engine, [], turn=turn, coins=coins)
        state.phase = "buy"
        if turn > 1:
            player.deck += cards("Forager", "Forager")
        offered = [get_card(n) for n in names if get_card(n).cost.coins <= coins]
        assert player.ai.choose_buy(state, [*offered, None]).name == expected


def test_engine_plays_a_squire_before_two_poor_houses():
    state, player = set_up(
        create_poor_house_and_squire_engine, ["Squire", "Poor House", "Poor House", "Province"], turn=9
    )
    assert pick_action(state, player) == "Squire"
    player.hand.pop(0)
    player.actions, player.coins = 0, 1
    option = player.ai.strategy.choose_squire_option(state, player, ["actions", "buys", "silver"])
    assert option == "actions"


def test_engine_trashes_shelters_before_coppers():
    state, player = set_up(create_poor_house_and_squire_engine, [])
    state.trash = cards("Copper")
    choices = cards("Copper", "Hovel", "Overgrown Estate", "Poor House")
    picked = player.ai.strategy.choose_card_to_trash_for_forager(state, player, choices)
    assert picked.name == "Overgrown Estate"


def test_graverobber_turns_hunting_grounds_into_a_province():
    state, player = set_up(create_graverobber_and_hunting_grounds, ["Hunting Grounds"], turn=8)
    play(state, player, "Graverobber")
    gained = sorted(c.name for c in player.discard)
    assert gained == ["Duchy", "Province"]


def test_unknown_setting_is_rejected():
    with pytest.raises(ValueError, match="Unknown settings"):
        PoorHouseShelters([("Gold", 99)], silver=3)


@pytest.mark.parametrize("factory", [
    create_poor_house_and_squire_engine,
    create_graverobber_and_hunting_grounds,
    create_pillage_and_gold,
])
def test_strategies_finish_games(factory):
    random.seed(3)
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.initialize_game(
        [GeneticAI(factory()), GeneticAI(create_pillage_and_gold())],
        cards(*load_board(BOARD).kingdom_cards),
        use_shelters=True,
    )
    while not state.is_game_over():
        state.play_turn()
    assert state.is_game_over(ignore_turn_limit=True)


def test_removal_records_match_the_saved_validation():
    rows = json.loads(Path("scripts/data/poor_house_shelters_validation.json").read_text())
    by_label = {row["label"]: row for row in rows}
    for (board, card), result in REMOVALS.items():
        if board == "poor-house-shelters":
            row = by_label[f"Skip {card}"]
            assert (result.games, result.wins, result.ties) == (row["games"], row["wins"], row["ties"])
            assert result.comparisons == len(rows)
