"""Exercise blind discovery without exposing any registered opponents."""

import json
import random
import runpy

import pytest

from dominion import search
from dominion.ai.gain_context import FreeGainContext
from dominion.analysis.challenge_matches import Match
from dominion.analysis.challengers import money_control, opening_candidates, refinements
from dominion.analysis.deck_plans import compile_plan, deck_plans
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.simulation import strategy_battle
from dominion.simulation.adversarial_league import genome_signature
from scripts import benchmark_blind_search as benchmark
from tests.test_shared_card_tactics import make_state


def test_scoring_plan_uses_turn_supply_and_current_buy_phase(tmp_path):
    board = load_board("boards/suzhou.txt")
    plan = next(p for p in deck_plans(board) if p.family == "Gain scoring")
    policy = compile_plan(board, plan)
    restored = search.save_strategy_as_python(
        policy, tmp_path / "scoring.py", "Scoring", clean_for_publication=False
    )
    assert genome_signature(restored) == genome_signature(policy)
    state, me = make_state(restored, names=[*board.kingdom_cards, "Province"])
    options = [
        get_card(n)
        for n in ("Mill", "Great Hall", "Groundskeeper", "Ironworks", "Province")
    ]

    def buy():
        return restored.choose_gain(state, me, options + [None]).name

    me.turns_taken = 1
    assert buy() == "Ironworks"
    me.turns_taken = 4
    assert buy() == "Groundskeeper"
    ctx = FreeGainContext.build(state, me, "Ironworks")
    assert restored.choose_free_gain(state, me, options[:2], ctx).name == "Great Hall"
    order = [rule.card for rule in policy.action_priority]
    assert (
        order.index("Crossroads")
        < order.index("Groundskeeper")
        < order.index("Ironworks")
    )
    me.cards_gained_this_buy_phase = 1
    assert buy() == "Great Hall"
    me.cards_gained_this_buy_phase = 0
    me.turns_taken = plan.score_turn
    assert buy() == "Province"
    me.turns_taken = 4
    state.supply["Province"] = 4
    assert buy() == "Province"


@pytest.mark.parametrize("gainer", ["Workshop", "Ironworks", "Armory"])
def test_plans_transfer_to_substitute_cards_and_ignore_order(gainer):
    board = BoardConfig(["Gardens", gainer, "Chapel", "Village", "Smithy"])
    plans = list(deck_plans(board))
    assert plans == list(deck_plans(BoardConfig(board.kingdom_cards[::-1])))
    rush = next(plan for plan in plans if plan.family == "Pile rush")
    assert rush.opening == gainer and rush.gains[0] == ("Gardens", 0)
    assert any(p.family == "Draw engine" and (gainer, 1) in p.build for p in plans)
    assert not list(deck_plans(BoardConfig(["Gardens", "Mine", "Remodel"])))


def test_retain_and_vary_plans_even_when_money_wins_the_screen():
    board = load_board("boards/suzhou.txt")
    money = money_control(board)
    rng = random.Random(22)
    classic = list(opening_candidates(board, money, rng, classic=True))
    assert not any(c.plan for c in classic)
    plans = [c for c in opening_candidates(board, money, rng) if c.plan]
    expanded = list(refinements(board, classic + plans, rng))
    assert set(c.plan for c in plans) <= set(c.plan for c in expanded)
    assert any(
        c.plan
        and c.plan.score_turn == plans[0].plan.score_turn + 2
        and c.plan.silver == plans[0].plan.silver - 1
        for c in expanded
    )


@pytest.mark.parametrize(
    ("classic", "path", "budget"),
    [
        (True, "boards/suzhou.txt", 3002),
        (False, "boards/suzhou.txt", 3002),
        (False, "boards/butcher_sentry.txt", 1000),
    ],
)
def test_blind_search_cannot_touch_library_and_spends_exact_budget(
    tmp_path, monkeypatch, classic, path, budget
):
    def forbid(*args, **kwargs):
        pytest.fail("Blind search tried to consult the strategy library")

    monkeypatch.setattr(search, "library_players", forbid)
    monkeypatch.setattr(strategy_battle, "StrategyLoader", forbid)
    seeds = {}

    def simulate(battle, matchups, *, first_seed, pairs):
        seeds.setdefault(first_seed, []).extend([pairs] * len(matchups))
        return [Match((0.5,) * pairs, 0, 0, 0) for _ in matchups]

    monkeypatch.setattr(search, "play_matches", simulate)
    record = search.run(
        path,
        tmp_path,
        blind=True,
        classic=classic,
        search_games=budget,
        validation_pairs=100,
    )
    assert record["blind"] and record["classic"] == classic
    assert record["search_games"] == record["search_budget"] == budget
    assert record["chained_draw"] == (not classic)
    if path == "boards/butcher_sentry.txt":
        proposals = [m["left"] for m in record["stages"][1]["matches"]]
        assert any(
            all(name in label for name in ("Sentry", "Artisan", "Laboratory", "Throne Room", "Candlestick Maker"))
            for label in proposals
        )
    assert record["pairs"] is None
    assert "skipped the strategy library" in (tmp_path / "index.html").read_text()
    assert seeds.pop(record["validation_seed"]) == [100]
    # Tied probes get one fresh rematch but cannot advance on another tie.
    assert len(seeds) == (5 if classic else 7)
    if not classic:
        assert record["stages"][3]["stage"] == "Explore"
        rematch = record["stages"][4]
        assert rematch["stage"] == "Develop"
        assert len(rematch["matches"]) == 1
        assert rematch["matches"][0]["left"] == record["refinement"]["near_tie"]
        assert record["refinement"]["advanced"] is None
    assert sum(sum(group) for group in seeds.values()) * 2 == budget
    assert all(max(group) - min(group) <= 1 for group in seeds.values())
    assert len(record["stages"][-1]["matches"]) == (3 if classic else 10)
    assert not record["promoted"]
    restored = runpy.run_path(str(tmp_path / "strategy.py"))["create_recommendation"]()
    assert genome_signature(restored) == genome_signature(
        money_control(load_board(path))
    )


def test_blind_search_rejects_named_opponent_and_partial_pairs(tmp_path):
    with pytest.raises(ValueError, match="named opponent"):
        search.run("boards/suzhou.txt", tmp_path, blind=True, incumbent="Example")
    with pytest.raises(ValueError, match="even"):
        search.run("boards/suzhou.txt", tmp_path, blind=True, search_games=1001)


def test_benchmark_plays_exported_fallback_on_fresh_common_shuffles(
    tmp_path, monkeypatch
):
    cases = benchmark.CASES[:1]
    stages = set()

    def simulate(battle, matchups, *, first_seed, pairs):
        stages.add(first_seed)
        return [Match((0.5,) * pairs, 0, 0, 0) for _ in matchups]

    monkeypatch.setattr(search, "play_matches", simulate)
    for method in benchmark.METHODS:
        benchmark.train(tmp_path, method, 1, 501, 3000, 100, cases=cases)

    def test_matches(battle, matchups, *, first_seed, pairs):
        assert all(abs(first_seed - seed) >= 1_000_000 for seed in stages)
        assert len(matchups) == 2 and pairs == 150
        for player, opponent in matchups:
            assert player.name == "Big Money Late Points"
            assert opponent.name == cases[0][1]
        return [Match((0.25,) * pairs, 0, 0, 0), Match((0.75,) * pairs, 0, 0, 0)]

    monkeypatch.setattr(benchmark, "play_matches", test_matches)
    benchmark.evaluate(tmp_path, 1, 501, 3000, 100, 150, cases=cases)
    (row,) = json.loads((tmp_path / "summary.json").read_text())["results"]
    assert row["change_interval"] == [0.5, 0.5]


def test_no_village_keeps_draw_that_replaces_its_action():
    board = BoardConfig(["Throne Room", "Smithy", "Sentry", "Laboratory"])
    plans = list(deck_plans(board))
    assert plans == list(deck_plans(BoardConfig(board.kingdom_cards[::-1])))
    pairs = {
        plan.build: compile_plan(board, plan)
        for plan in plans if plan.family == "Draw engine" and len(plan.build) == 2
    }
    assert (("Sentry", 1), ("Laboratory", 4)) in pairs
    throne = pairs[(("Throne Room", 1), ("Laboratory", 4))]
    assert [r.card for r in throne.action_priority] == ["Throne Room", "Laboratory"]


def test_butcher_upgrades_survive_refinement_export_and_play(tmp_path):
    board = BoardConfig(["Butcher", "Smithy", "Laboratory"])
    money = money_control(board)
    rng = random.Random(42)
    seeds = list(opening_candidates(board, money, rng))
    partners = {
        tuple(rule.card for rule in c.player.action_priority)
        for c in seeds if c.family == "Butcher upgrades"
    }
    assert {("Butcher",), ("Laboratory", "Butcher"), ("Butcher", "Smithy")} <= partners
    assert not any(
        c.family == "Butcher upgrades"
        for c in opening_candidates(board, money, rng, classic=True)
    )
    initial = {genome_signature(seed.player) for seed in seeds}
    policy = next(
        c.player for c in refinements(board, seeds, rng)
        if c.family == "Butcher upgrades"
        and [r.card for r in c.player.action_priority] == ["Butcher", "Smithy"]
        and genome_signature(c.player) not in initial
    )
    saved = search.save_strategy_as_python(
        policy, tmp_path / "butcher.py", "Upgrades", clean_for_publication=False
    )
    assert genome_signature(saved) == genome_signature(policy)
    state, me = make_state(saved, names=("Province", "Duchy", "Gold", "Silver"))
    state.supply["Province"] = 4
    me.hand = [get_card("Gold"), get_card("Silver"), get_card("Copper")]
    # $6 in hand and two new Coffers already buy Province. With $5 in hand
    # instead, the same Gold should be turned into a Province directly.
    get_card("Butcher").play_effect(state)
    assert me.coin_tokens == 2 and not state.trash
    me.coin_tokens = 0
    me.hand.pop()
    get_card("Butcher").play_effect(state)
    assert [c.name for c in state.trash] == ["Gold"]
    assert me.gained_cards_this_turn == ["Province"]
    assert me.coin_tokens == 0
