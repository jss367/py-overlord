"""The simulator should challenge a policy, test the saved player and keep a safe fallback."""

from itertools import combinations
import json
import random
import runpy

import pytest

from dominion import search
from dominion.ai.gain_context import FreeGainContext
from dominion.analysis.challenge_matches import (
    Match,
    compare_control,
    play_matches,
    verdict,
)
from dominion.analysis.challengers import (
    distinct,
    diverse_leaders,
    opening_candidates,
    refinements,
)
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.genetic_trainer import GeneticTrainer
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.seed_policy import mutate_parameters
from dominion.strategy.strategies.big_money import create_big_money_late_points
from dominion.strategy.strategies.challenger_winners import (
    create_buy_workshop_gain_gardens,
    create_suzhou_great_hall_engine,
)
from dominion.strategy.strategies.suzhou_groundskeeper import (
    create_suzhou_groundskeeper_engine,
)
from tests.test_shared_card_tactics import make_state


def test_proposals_follow_the_board_and_preserve_different_plans():
    board = BoardConfig(["Village", "Smithy", "Militia", "Chapel"])
    money = create_big_money_late_points()
    rng = random.Random(41)
    candidates = list(distinct(opening_candidates(board, money, rng), money))
    assert {c.focal for c in candidates if c.focal} == set(board.kingdom_cards)
    assert len({genome_signature(c.player) for c in candidates}) == len(candidates)
    # The first several proposals are money variants. Even a low-ranked
    # engine is guaranteed a slot.
    assert {c.family for c in diverse_leaders(candidates, 2)} == {"money", "engine"}
    expanded = list(refinements(board, candidates, rng))
    assert any(
        [r.card for r in c.player.action_priority] == ["Village", "Smithy"]
        and c.family == "combination"
        for c in expanded
    )


def test_free_gain_is_an_independent_decision_and_survives_tuning(tmp_path):
    board = load_board("boards/suzhou.txt")
    original = create_suzhou_groundskeeper_engine()
    winner = create_suzhou_great_hall_engine()
    plan = next(
        c.player
        for c in opening_candidates(board, original, random.Random(41))
        if c.family == "gain" and c.player.free_gain_priority[1].card == "Great Hall"
    )
    assert plan.strategy_parameters() == original.strategy_parameters()
    assert original.free_gain_priority is None
    state, player = make_state(names=board.kingdom_cards)
    choices = [get_card("Mill"), get_card("Great Hall")]
    context = FreeGainContext.build(state, player, "Ironworks")
    assert original.choose_free_gain(state, player, choices, context).name == "Mill"
    assert plan.choose_free_gain(state, player, choices, context).name == "Great Hall"
    trainer = GeneticTrainer(board.kingdom_cards, log_folder=str(tmp_path))
    for child in (
        mutate_parameters(winner, 1, random.Random(3)),
        trainer._crossover(winner, original),
    ):
        assert child.free_gain_priority is not winner.free_gain_priority
        assert (
            child.choose_free_gain(state, player, choices, context).name == "Great Hall"
        )


def test_workshop_specialist_buys_the_gainer_and_gains_the_points():
    policy = create_buy_workshop_gain_gardens()
    state, player = make_state(policy, names=("Gardens", "Workshop"))
    choices = [get_card("Workshop"), get_card("Gardens")]
    assert policy.choose_gain(state, player, choices + [None]).name == "Workshop"
    get_card("Workshop").play_effect(state)
    assert state.supply == {"Workshop": 10, "Gardens": 9}


def test_mirror_pairs_are_balanced_and_independent_of_worker_count():
    money = create_big_money_late_points()
    board = load_board("boards/suzhou.txt")
    winner = create_suzhou_great_hall_engine()
    results = []
    for workers in (1, 2):
        with StrategyBattle(
            board_config=board, workers=workers, log_frequency=0
        ) as battle:
            mirror, match = play_matches(
                battle, [(money, money), (winner, money)], first_seed=300, pairs=5
            )
            assert mirror.shares == (0.5,) * 5 and mirror.margin == 0
            results.append(match)
    assert results[0] == results[1]


def test_promotion_uses_pair_averages_and_rejects_caps_and_tiny_samples():
    assert verdict(Match((1,) * 99, 10, 0, 0))["status"] == "insufficient games"
    assert verdict(Match((1,) * 100, 10, 0, 1))["status"] == "incomplete"
    assert verdict(Match((0.5,) * 100, 10, 0, 0))["status"] == "inconclusive"
    match = Match((0, 1) * 50, 0, 0, 0)
    assert verdict(match)["interval"] == pytest.approx([0.4003, 0.5997], abs=0.001)
    # Differences are paired too. Identical scores on each shuffle cancel.
    assert compare_control(match, match)["difference_interval"] == [0, 0]
    incomplete = Match((0.5,) * 100, 0, 0, 1)
    assert compare_control(incomplete, match)["status"] == "incomplete"


@pytest.mark.parametrize(
    ("direct", "control", "promote"),
    [(1, 1, True), (1, 0, False), (0.5, None, False), (0, None, False)],
)
def test_one_locked_challenger_and_independent_control(
    tmp_path, monkeypatch, direct, control, promote
):
    lock_path = tmp_path / "selection.json"
    ranges = []
    validation_calls = []

    def simulate(battle, matchups, *, first_seed, pairs):
        ranges.append(range(first_seed, first_seed + pairs))

        def score(share):
            return Match((share,) * pairs, 0, 0, 0)

        if not lock_path.exists():
            return [score(0.5) for _ in matchups]
        locked = json.loads(lock_path.read_text())
        assert "validation" not in locked
        saved = runpy.run_path(str(tmp_path / "challenger.py"))["create_challenger"]()
        validation_calls.append(first_seed)
        if first_seed == locked["validation_seed"]:
            assert len(matchups) == 1
            assert genome_signature(matchups[0][0]) == genome_signature(saved)
            return [score(direct)]
        assert first_seed == locked["control_seed"] and control is not None
        assert len(matchups) == 2
        assert genome_signature(matchups[1][0]) == genome_signature(saved)
        assert matchups[0][1].name == matchups[1][1].name == "Big Money Late Points"
        return [score(0.5), score(control)]

    monkeypatch.setattr(search, "play_matches", simulate)
    result = search.run(
        "boards/suzhou.txt",
        tmp_path,
        incumbent="Suzhou Groundskeeper Engine",
        seed=41,
        pairs=2,
        validation_pairs=100,
    )
    assert result == json.loads((tmp_path / "result.json").read_text())
    assert result["promoted"] is promote
    page = (tmp_path / "index.html").read_text()
    assert ("Adopt the challenger" if promote else "Keep the incumbent") in page
    assert 'href="strategy.py"' in page
    if control == 0:
        assert "regression" in page
    assert len(validation_calls) == (1 if control is None else 2)
    assert all(
        a.stop <= b.start or b.stop <= a.start for a, b in combinations(ranges, 2)
    )
    restored = runpy.run_path(str(tmp_path / "strategy.py"))["create_recommendation"]()
    expected = (
        runpy.run_path(str(tmp_path / "challenger.py"))["create_challenger"]()
        if promote
        else create_suzhou_groundskeeper_engine()
    )
    assert genome_signature(restored) == genome_signature(expected)


def test_automatic_opponent_falls_back_to_money_without_library(monkeypatch):
    board = BoardConfig(["Smithy"])
    with StrategyBattle(board_config=board, log_frequency=0) as battle:
        searcher = search.Search(battle, seed=12, pairs=1)
        with pytest.raises(ValueError, match="Unknown incumbent"):
            searcher.incumbent("nonexistent")
        monkeypatch.setattr(search, "library_players", lambda _: [])
        assert searcher.incumbent(None).player.name == "Big Money Late Points"
        assert not searcher.history


def test_library_tournament_uses_only_available_cards_and_returns_best_record(
    monkeypatch,
):
    board = load_board("boards/suzhou.txt")
    players = search.library_players(board)
    assert "Suzhou Great Hall Engine" in {c.player.name for c in players}
    partial = BoardConfig([c for c in board.kingdom_cards if c != "Great Hall"])
    assert "Suzhou Great Hall Engine" not in {
        c.player.name for c in search.library_players(partial)
    }

    def beat_money(battle, matchups, *, first_seed, pairs):
        return [
            Match((0.0 if a.name == "Big Money Late Points" else 0.5,) * pairs, 0, 0, 0)
            for a, _ in matchups
        ]

    monkeypatch.setattr(search, "play_matches", beat_money)
    with StrategyBattle(board_config=board, log_frequency=0) as battle:
        searcher = search.Search(battle, seed=5, pairs=5)
        assert searcher.incumbent(None).family == "library"
        assert searcher.history[0]["stage"] == "Choose incumbent"


def test_recommendation_page_exposes_the_ironworks_rule():
    page = search.render_search_page(
        create_suzhou_great_hall_engine(),
        load_board("boards/suzhou.txt"),
        dict(
            validation=dict(
                win_share=0.64, interval=[0.61, 0.67], games=2000, status="improved"
            ),
            board="suzhou.txt",
            promoted=True,
            search_games=200,
            incumbent_name="A < B",
        ),
    )
    assert "A &lt; B" in page
    assert "Groundskeeper (up to 4)" in page
    assert "Use the separate free-gain list for Ironworks" in page
    gains = page.split("Free Gain Priority</h2>")[1].split("</section>")[0]
    assert gains.index("Great Hall") < gains.index("Mill") < gains.index("Nobles")


def test_library_winner_must_also_beat_the_money_control(monkeypatch):
    board = load_board("boards/suzhou.txt")

    # Money loses to A and beats B. B beats A by enough to win on average.
    def matchups(*args, **kwargs):
        return [Match((x,) * 10, 0, 0, 0) for x in (0, 0.75, 0)]

    options = [
        search.Candidate("library", "A", create_suzhou_groundskeeper_engine()),
        search.Candidate("library", "B", create_suzhou_great_hall_engine()),
    ]
    monkeypatch.setattr(search, "play_matches", matchups)
    monkeypatch.setattr(search, "library_players", lambda _: options)
    with StrategyBattle(board_config=board, log_frequency=0) as battle:
        assert search.Search(battle, seed=5, pairs=5).incumbent(None).label == "A"


def test_extra_basic_piles_are_used_by_money_and_challengers():
    board = BoardConfig(["Smithy", "Colony", "Platinum"])
    money = search.money_control(board)
    assert [r.card for r in money.gain_priority[:3]] == [
        "Colony",
        "Platinum",
        "Province",
    ]
    probes = [c for c in opening_candidates(board, money, random.Random(5)) if c.focal]
    assert {c.focal for c in probes} == {"Smithy"}
    for c in probes:
        assert [r.card for r in c.player.gain_priority[:3]] == [
            "Colony",
            "Platinum",
            "Province",
        ]
        assert c.player.treasure_priority[0].card == "Platinum"
