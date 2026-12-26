from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from dominion.strategy.strategies.baron_crossroads import create_baron_and_crossroads
from scripts.search_baron import make


def test_catalog_matches_validated_baron_purchases():
    strategy = create_baron_and_crossroads()
    assert strategy.params == make("G l B2 S X3").params
    state = GameState(players=[], supply={"Province": 8})

    player = PlayerState(ai=None)
    choices = [get_card(n) for n in ["Crossroads", "Silver", "Baron"]]
    assert strategy.choose_gain(state, player, choices).name == "Baron"
    player.hand = [get_card("Baron"), get_card("Baron")]
    assert strategy.choose_gain(state, player, choices).name == "Silver"
    assert (
        strategy.choose_action(
            state, player, [get_card("Baron"), get_card("Crossroads")]
        ).name
        == "Crossroads"
    )
    assert strategy.choose_action(state, player, [get_card("Baron")]).name == "Baron"


def test_paired_baron_experiment_replays_saved_opening_seeds(monkeypatch):
    from scripts.search_baron import BOARD, play

    monkeypatch.setenv("PY_OVERLORD_RECORD", "0")
    scores, (bought, skipped, extra) = play(
        ("G l B2 S X3", "G l S X3", 890000, 3, BOARD.kingdom_cards)
    )
    assert len(scores) == 3
    assert all(score in (0, 0.25, 0.5, 0.75, 1) for score in scores)
    assert 0 < extra <= bought <= 6
    assert skipped == 0
