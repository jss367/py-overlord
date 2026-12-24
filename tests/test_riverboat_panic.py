"""Integration checks for the Gold Mine setup and the decisions used in the search."""

from collections import Counter
import json
from pathlib import Path

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.prophecies.registry import get_prophecy
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.strategies.riverboat_panic import RiverboatPanic, create_soothsayer_ronin
from dominion.strategy.strategy_loader import StrategyLoader
from tests.utils import DummyAI


BOARD = load_board(Path("boards/riverboat_panic.txt"))


def setup(**options):
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.initialize_game(
        [GeneticAI(RiverboatPanic(**options)), DummyAI()],
        [get_card(n) for n in BOARD.kingdom_cards],
        events=[get_event(n) for n in BOARD.events],
        prophecy=get_prophecy(BOARD.prophecy),
        riverboat_set_aside=get_card(BOARD.riverboat),
    )
    player = state.current_player
    player.turns_taken = 5
    player.hand = []
    player.deck = []
    player.discard = []
    player.actions = player.buys = 1
    state.phase = "action"
    return state, player


def test_board_passes_the_set_aside_to_battle(monkeypatch):
    assert len(BOARD.kingdom_cards) == 10
    battle = StrategyBattle(board_config=BOARD, log_frequency=0)
    seen = []

    def end(state):
        assert state.sun_tokens == 5 and state.prophecy.name == "Panic"
        assert [e.name for e in state.events] == ["Continue"]
        assert "Gold Mine" not in state.supply
        seen.append(state.riverboat_set_aside.name)
        return True

    monkeypatch.setattr(GameState, "is_game_over", end)
    battle.run_game(DummyAI(), DummyAI(), BOARD.kingdom_cards)
    assert set(seen) == {"Gold Mine"}


@pytest.mark.parametrize("target", ["Gold", "Plaza", "Soothsayer", "Wharf"])
def test_reject_invalid_riverboat_targets(tmp_path, target):
    path = tmp_path / "board.txt"
    path.write_text(f"Riverboat\nSoothsayer\nRiverboat: {target}\n")
    with pytest.raises(ValueError, match="Riverboat"):
        load_board(path)


@pytest.mark.parametrize("mine, debt", [("always", 4), ("never", 0)])
def test_gold_mine_has_an_optional_gain_and_always_draws(mine, debt):
    state, player = setup(mine=mine)
    player.deck = [get_card("Copper")]
    get_card("Riverboat").on_duration(state)
    assert player.debt == debt
    assert player.count("Gold") == int(bool(debt))
    assert player.actions == player.buys == 2
    assert player.hand[0].name == "Copper"


def test_plaza_discards_only_copper():
    state, player = setup()
    player.hand = [get_card("Gold")]
    get_card("Plaza").on_play(state)
    assert player.coin_tokens == 0
    player.hand.append(get_card("Copper"))
    get_card("Plaza").on_play(state)
    assert player.coin_tokens == 1
    assert [c.name for c in player.hand] == ["Gold"]


@pytest.mark.parametrize(
    "price, gains",
    [
        (6, ["Plaza", "Plaza"]),
        (7, ["Soothsayer", "Butcher"]),
    ],
)
def test_overpay_chooses_each_action_separately(price, gains):
    state, player = setup(mason=6)
    player.coins = price
    state.phase = "buy"
    state.handle_buy_phase()
    assert [c.name for c in player.discard] == ["Stonemason", *gains]
    for name, amount in Counter(gains).items():
        assert state.supply[name] == 10 - amount


def test_continue_gets_two_duchies_from_a_gold_kept_in_hand():
    state, player = setup(finish=1)
    state.supply["Province"] = 1
    player.hand = [get_card("Gold"), get_card("Silver")]
    state.phase = "treasure"
    state.handle_treasure_phase()
    assert [c.name for c in player.hand] == ["Gold"]
    state.handle_buy_phase()
    assert player.bought_this_turn == ["Continue"]
    assert player.debt == 6
    assert [c.name for c in state.trash] == ["Gold"]
    assert player.count("Duchy") == 2 and state.supply["Duchy"] == 6


def test_butcher_preserves_a_purchase_and_takes_both_provinces_when_possible():
    for silvers, provinces in [(2, 1), (4, 2)]:
        state, player = setup(upgrade="early")
        player.hand = [get_card("Butcher"), get_card("Gold")] + [
            get_card("Silver") for _ in range(silvers)
        ]
        state.handle_action_phase()
        state.handle_treasure_phase()
        state.handle_buy_phase()
        assert player.bought_this_turn == ["Province"]
        assert player.count("Province") == provinces
        assert player.count("Gold") == 2 - provinces


@pytest.mark.parametrize(
    ("coins", "buy"),
    [
        (2, None),
        (3, "Silver"),
        (4, "River Shrine"),
        (5, "Soothsayer"),
    ],
)
def test_registered_opening(coins, buy):
    state, player = setup()
    player.ai = GeneticAI(StrategyLoader().get_strategy("Soothsayer and Ronin"))
    player.coins = coins
    player.turns_taken = 1
    state.phase = "buy"
    state.handle_buy_phase()
    assert player.bought_this_turn == ([buy] if buy else [])


def test_shrine_gains_a_plaza_by_passing_on_copper():
    state, player = setup(**create_soothsayer_ronin().strategy_parameters())
    player.in_play = [get_card("River Shrine")]
    state.prophecy.is_active = True
    state.sun_tokens = 0
    state.phase = "buy"
    state.handle_buy_phase()
    assert not player.bought_this_turn
    state.handle_night_phase()
    state.handle_cleanup_phase()
    assert player.count("Plaza") == 1


def test_shrine_and_shadow_draw_can_share_a_turn():
    state, player = setup(**create_soothsayer_ronin().strategy_parameters())
    player.actions = 2
    player.hand = [get_card(name) for name in ("River Shrine", "Curse", "Estate", "Silver")]
    player.deck = [get_card("Ronin")] + [get_card("Copper") for _ in range(7)]
    state.handle_action_phase()
    assert [c.name for c in player.in_play] == ["River Shrine", "Ronin"]
    assert [c.name for c in state.trash] == ["Curse", "Estate"]
    assert len(player.hand) == 7


def test_registered_policy_matches_selection_and_saved_games():
    from scripts.search_riverboat_panic import panic_options

    strategy = create_soothsayer_ronin()
    assert strategy.params == RiverboatPanic(**panic_options()["shrine-4/7"]).params
    for filename, count in [("validation", 19), ("openings", 4)]:
        data = json.loads(Path(f"scripts/data/riverboat_panic_{filename}.json").read_text())
        assert data["selected"] == json.loads(json.dumps(strategy.params))
        assert len(data["matches"]) == count
        for row in data["matches"].values():
            counts = Counter(row["stats"])
            assert counts["truncated"] == 0
            assert counts["win"] + counts["tie"] + counts["loss"] == 2 * data["pairs"]
            assert row["share"] == (counts["win"] + counts["tie"] / 2) / (2 * data["pairs"])
            if filename == "openings":
                assert counts["opening_5_2"] == 2 * data["pairs"]


@pytest.mark.parametrize(
    ("owned", "provinces", "plazas", "expected"),
    [
        ([], 8, 10, "Soothsayer"),
        (["Soothsayer", "River Shrine"], 8, 10, "Ronin"),
        (["Soothsayer", "River Shrine", "Ronin"], 8, 10, "Stonemason"),
        (["Soothsayer", "River Shrine", "Ronin"], 8, 1, "Soothsayer"),
        (["Soothsayer", "River Shrine", "Ronin", "Stonemason"], 8, 8, "Soothsayer"),
        (["Soothsayer", "River Shrine", "Ronin"], 4, 10, "Duchy"),
    ],
)
def test_selective_double_plaza(owned, provinces, plazas, expected):
    state, player = setup()
    player.ai = GeneticAI(StrategyLoader().get_strategy("Soothsayer and Ronin with Double Plaza"))
    state.supply.update(Province=provinces, Plaza=plazas)
    player.discard = [get_card(name) for name in owned]
    player.coins, player.coin_tokens = 4, 2
    state.phase = "buy"
    state.play_turn()
    assert player.bought_this_turn == [expected]
    if expected == "Stonemason":
        assert player.gained_cards_this_turn == ["Stonemason", "Plaza", "Plaza"]
        assert not player.coins and not player.coin_tokens


def test_six_dollar_branch_leaves_original_game_and_shuffle_untouched():
    import random

    from scripts.compare_riverboat_decisions import PLAN, alternative, deal

    state, ais = deal((PLAN, PLAN), 300000, 0)
    while state.phase != "buy":
        state.play_turn()
    player = state.current_player
    player.coins = 6
    rng = random.getstate()
    supply = state.supply.copy()
    assert alternative(state) is not None
    assert random.getstate() == rng
    assert state.supply == supply and state.phase == "buy" and player.ai is ais[0]
    state.play_turn()
    assert player.bought_this_turn == ["Soothsayer"]


def test_search_includes_river_shrine_cleanup_gain(monkeypatch):
    from scripts import search_riverboat_panic as search

    state, player = setup(**create_soothsayer_ronin().strategy_parameters())
    player.in_play = [get_card("River Shrine")]
    state.phase = "cleanup"
    state.supply["Province"] = 0
    monkeypatch.setattr(search, "deal", lambda *_: (state, [p.ai for p in state.players]))
    _, stats = search.game((None, None), 0, 0)
    assert player.gained_cards_last_turn == ["Estate"]
    assert stats["Estate"] == 1


@pytest.mark.parametrize(
    ("owned", "provinces", "gains"),
    [
        ([], 8, ["Stonemason", "Soothsayer", "Ronin"]),
        (["Soothsayer"], 8, ["Stonemason", "Soothsayer", "Ronin"]),
        (["Soothsayer", "River Shrine", "Ronin"], 8, ["Soothsayer"]),
        (["Soothsayer"], 4, ["Duchy"]),
    ],
)
def test_exact_seven_pair_when_missing_a_card(owned, provinces, gains):
    from scripts.search_riverboat_stonemason import DOUBLE, MasonTrial

    state, player = setup()
    player.ai = GeneticAI(MasonTrial(**DOUBLE, seven="missing"))
    player.discard = [get_card(name) for name in owned]
    state.supply["Province"] = provinces
    state.phase = "buy"
    player.coins, player.coin_tokens = 5, 2
    state.play_turn()
    assert player.gained_cards_this_turn == gains


@pytest.mark.parametrize(
    ("provinces", "duchies", "trash", "gains"),
    [(8, 8, "Stonemason", 0), (4, 8, "Gold", 2), (4, 1, "Stonemason", 0)],
)
def test_broker_vs_immediate_duchies(provinces, duchies, trash, gains):
    from scripts.search_riverboat_stonemason import RICE, MasonTrial

    state, player = setup()
    player.ai = GeneticAI(MasonTrial(**RICE, broker="split"))
    player.hand = [get_card(n) for n in ("Rice Broker", "Stonemason", "Gold")]
    player.deck = [get_card("Silver") for _ in range(5)]
    state.supply.update(Province=provinces, Duchy=duchies)
    state.play_turn()
    assert [c.name for c in state.trash] == [trash]
    assert player.count("Duchy") == gains
    if trash == "Stonemason":
        assert [c.name for c in player.hand].count("Silver") == 5


def test_river_shrine_protects_only_last_stonemason():
    from scripts.search_riverboat_stonemason import DOUBLE, MasonTrial

    state, player = setup()
    player.ai = GeneticAI(MasonTrial(**DOUBLE, shrine="last"))
    player.hand = [get_card(n) for n in ("River Shrine", "Stonemason", "Stonemason")]
    state.play_turn()
    assert [c.name for c in state.trash] == ["Stonemason"]
    assert player.count("Stonemason") == 1


def test_trashing_comparison_does_not_change_game_or_shuffle():
    import random

    from dominion.game.outcome import GameOutcome
    from dominion.strategy.strategies.riverboat_panic import create_soothsayer_ronin_double_plaza
    from scripts.compare_riverboat_trashing import Observe
    from scripts.search_riverboat_engines import Trial, engines
    from scripts.search_riverboat_panic import deal

    def finish(observe):
        state, _ = deal(
            (Trial(**engines()["instead/8"]), create_soothsayer_ronin_double_plaza()), 420000, 0
        )
        if observe:
            forks = []
            for player in state.players:
                player.ai = Observe(player.ai.strategy, forks)
        while not state.is_game_over():
            state.play_turn()
        if observe:
            assert {row[1] for row in forks} == {"Rice Broker", "River Shrine"}
        return GameOutcome.from_state(state), random.getstate()

    assert finish(False) == finish(True)


def test_broker_pair_override_leaves_other_overpays_intact():
    from scripts.search_riverboat_stonemason import RICE, MasonTrial

    for ronin, expected in [
        (False, ["Soothsayer", "Ronin"]),
        (True, ["Rice Broker", "Butcher"]),
    ]:
        state, player = setup()
        player.ai = GeneticAI(MasonTrial(**RICE, seven="missing"))
        player.discard = [get_card("Soothsayer"), get_card("River Shrine")]
        if ronin:
            player.discard.append(get_card("Ronin"))
        state.phase = "buy"
        player.coins = 7
        state.play_turn()
        assert player.gained_cards_this_turn == ["Stonemason", *expected]
