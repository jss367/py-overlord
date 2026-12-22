"""Archive and replay at the public battle boundary, including spawned workers."""

from contextlib import closing
from copy import deepcopy
import json
import random

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.challenge_matches import play_matches
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.game.invariants import check_outcome, check_resources
from dominion.game.outcome import GameOutcome
from dominion.replay import recheck, replay_local
from dominion.simulation import evidence
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from tests.test_shared_card_tactics import make_state


@pytest.fixture
def archive(monkeypatch, tmp_path):
    root = tmp_path / "experiments"
    monkeypatch.setattr(evidence, "archive_dir", lambda: root)
    monkeypatch.setenv("PY_OVERLORD_RECORD", "1")
    return root


@pytest.mark.parametrize("workers", [1, 2])
def test_battle_replay_preserves_seats_filters_changes_and_never_overwrites(archive, workers):
    board = BoardConfig(["Smithy", "Patrician"], card_cost_reduction=1)
    with StrategyBattle(board_config=board, workers=workers, log_frequency=0) as battle:
        random.seed(401)
        results = battle.run_battle("Big Money Smithy", "Double Smithy", 4)
        path = battle.archive_path
    with closing(evidence.database(path)) as db:
        baseline = list(db.execute("SELECT * FROM games"))
        assert len(baseline) == results["games_played"] == 4
        setups = [json.loads(r[0]) for r in db.execute("SELECT data FROM setups")]
        assert all("Emporium" in s["cards"] for s in setups)
        assert all(s["board"]["card_cost_reduction"] == 1 for s in setups)
        assert {s["players"][0]["name"] for s in setups} == {"Double Smithy", "BigMoneySmithy"}
        sources = json.loads(db.execute("SELECT value FROM metadata").fetchone()[0])["sources"]
        assert not recheck(db, sources)
        changed = deepcopy(sources)
        changed["modules"]["dominion/cards/intrigue/patrol.py"][0] = "other"
        assert not recheck(db, changed)
        changed["modules"]["dominion/cards/empires/emporium.py"][0] = "fixed"
        before = random.getstate()
        counts = recheck(db, changed)
        assert counts["games"] == 4 and not counts["different_records"]
        assert random.getstate() == before
        assert not recheck(db, changed)
        assert list(db.execute("SELECT * FROM games")) == baseline
        assert db.execute("SELECT COUNT(*) FROM rechecks").fetchone() == (4,)
        changed["shared"] = "new rules"
        assert recheck(db, changed)["games"] == 4
        changed["modules"]["dominion/cards/intrigue/patrol.py"][0] = "unrelated"
        assert not recheck(db, changed)
    assert list(archive.glob("*.sqlite3")) == [path]


def test_search_replays_anonymous_strategies_and_unseeded_serial_games(archive):
    a = EnhancedStrategy()
    a.name = "Anonymous"
    a.gain_priority = [PriorityRule("Province"), PriorityRule("Gold"), PriorityRule("Silver")]
    b = deepcopy(a)
    b.gain_priority.insert(2, PriorityRule("Smithy", PriorityRule.max_in_deck("Smithy", 1)))
    with StrategyBattle(board_config=BoardConfig(["Smithy"]), workers=2, log_frequency=0) as battle:
        play_matches(battle, [(a, b)], first_seed=2**64, pairs=2)
        battle.run_game(GeneticAI(a), GeneticAI(b), ["Smithy"])
        path = battle.archive_path
    with closing(evidence.database(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM games WHERE rng IS NOT NULL").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM games WHERE seed=?", (str(2**64),)).fetchone() == (2,)
    assert not replay_local(cards={"Inn"})
    counts = replay_local(run=path.name, cards={"Smithy"})
    assert counts["games"] == 5 and not counts["different_records"]
    with pytest.raises(ValueError, match="No such local"):
        replay_local(run="../untrusted.sqlite3")


def test_replay_reports_changed_winners_and_catches_corruption(archive):
    with StrategyBattle(kingdom_cards=["Smithy"], log_frequency=0) as battle:
        battle.run_battle("Big Money", "Double Smithy", 1)
        path = battle.archive_path
    with closing(evidence.database(path)) as db:
        synthetic = json.dumps({"winners": [], "termination_reason": "turn_limit"})
        with db:
            db.execute("UPDATE games SET outcome=?", (synthetic,))
        assert recheck(db, evidence.sources(), force=True)["different_results"] == 1
        with db:
            db.execute("DELETE FROM policies")
        with pytest.raises(ValueError, match="Missing policy"):
            recheck(db, evidence.sources(), force=True)


def test_resource_checks_reject_negative_balances_and_malformed_piles():
    state, p = make_state()
    p.coin_tokens = -1
    with pytest.raises(AssertionError, match="negative coin_tokens"):
        check_resources(state)
    p.coin_tokens = 0
    state.pile_order["Knights"] = [get_card("Dame Anna").name]
    with pytest.raises(AssertionError, match="pile accounting"):
        check_resources(state)


@pytest.mark.parametrize("turns,winners,reason", [
    ((9, 9), (0,), "province_depleted"),
    ((10, 9), (0,), "province_depleted"),
    ((9, 9), (0, 1), "turn_limit"),
])
def test_regrading_catches_invalid_winners(turns, winners, reason):
    with pytest.raises(AssertionError, match="wrong winners"):
        check_outcome(GameOutcome((25, 25), turns, winners, reason))


def test_gain_checks_catch_gains_that_conserve_every_card(monkeypatch):
    from dominion.cards.gain_decisions import gain_selected
    state, p = make_state(names=("Silver", "Gold"))
    def gain(name):
        card = get_card(name)
        gain_selected(state, p, card, choices=[card], source="Workshop")
    with pytest.raises(AssertionError, match="current cost"):
        gain("Gold")
    workshop = get_card("Workshop")
    monkeypatch.setattr(workshop, "play_effect", lambda state: (gain("Silver"), gain("Silver")))
    with pytest.raises(AssertionError, match="exceeded its gain limit"):
        workshop.on_play(state)
    assert state.supply["Silver"] == 9
    # A genuine replay starts a fresh allowance.
    get_card("Workshop").on_play(state)
    assert state.supply["Silver"] == 8


def test_direct_research_loop_replays_setup_and_does_not_log_rollouts(archive):
    from copy import deepcopy
    from dominion.game.game_state import GameState
    from dominion.strategy.strategy_loader import StrategyLoader
    from dominion.projects.registry import get_project

    loader = StrategyLoader()
    state = GameState([])
    state.log_callback = lambda *_: None
    players = [GeneticAI(loader.get_strategy(n)) for n in ("Big Money", "Double Smithy")]
    state.initialize_game(players, [get_card("Smithy")])
    state.players[0].projects.append(get_project("Capitalism"))
    assert deepcopy(state)._direct_game is None
    while not state.is_game_over():
        state.play_turn()
    evidence._direct_recorder.cache_clear()
    counts = replay_local(force=True)
    assert counts["games"] == 1 and counts["different_records"] == 0


def test_replay_skips_unsafe_archive_and_finishes_the_remaining_games(archive):
    with StrategyBattle(kingdom_cards=["Smithy"], log_frequency=0) as battle:
        battle.run_battle("Big Money", "Double Smithy", 1)
        path = battle.archive_path
    (archive / "000-link.sqlite3").symlink_to(path)
    with pytest.raises(ExceptionGroup) as errors:
        replay_local(force=True)
    assert len(errors.value.exceptions) == 1
    assert isinstance(errors.value.exceptions[0], PermissionError)
    with closing(evidence.database(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM rechecks").fetchone() == (1,)
