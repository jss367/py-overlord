"""Tests for the ground-truth calibration suite.

The calibration suite pairs boards with community-known best strategies so
the evolution pipeline can be scored against an external reference instead
of only against itself.
"""

import pytest

from dominion.analysis.calibration import (
    BoardSummary,
    CALIBRATION_SUITE,
    entries_for_keys,
    evolve_and_evaluate,
    gap_points,
    load_outcomes_json,
    MatchOutcome,
    render_comparison,
    render_evolve_report,
    render_sanity_report,
    save_outcomes_json,
    summarize_by_board,
    wilson_interval,
)
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import PriorityRule
from dominion.strategy.strategy_loader import StrategyLoader

BASIC_SUPPLY = {
    "Copper",
    "Silver",
    "Gold",
    "Platinum",
    "Estate",
    "Duchy",
    "Province",
    "Colony",
    "Curse",
}


@pytest.fixture(scope="module")
def loader():
    return StrategyLoader()


def test_suite_is_nonempty_with_unique_keys():
    keys = [entry.key for entry in CALIBRATION_SUITE]
    assert len(keys) >= 8
    assert len(set(keys)) == len(keys)


def test_entries_for_keys_filters_and_rejects_unknown():
    all_entries = entries_for_keys(None)
    assert list(all_entries) == list(CALIBRATION_SUITE)

    first = CALIBRATION_SUITE[0]
    assert [e.key for e in entries_for_keys([first.key])] == [first.key]

    with pytest.raises(ValueError, match="no-such-board"):
        entries_for_keys(["no-such-board"])


@pytest.mark.parametrize("entry", CALIBRATION_SUITE, ids=lambda e: e.key)
def test_board_file_loads_and_all_cards_resolve(entry):
    config = load_board(entry.board_path())
    assert len(config.kingdom_cards) == 10
    for name in config.kingdom_cards:
        get_card(name)  # raises on unknown card


@pytest.mark.parametrize("entry", CALIBRATION_SUITE, ids=lambda e: e.key)
def test_known_best_strategy_loads_and_fits_board(entry, loader):
    strategy = loader.get_strategy(entry.known_best)
    assert strategy is not None, f"strategy {entry.known_best!r} not registered"

    config = load_board(entry.board_path())
    allowed = set(config.kingdom_cards) | BASIC_SUPPLY
    for rules in (
        strategy.gain_priority,
        strategy.action_priority,
        strategy.treasure_priority,
        strategy.trash_priority,
    ):
        for rule in rules:
            if isinstance(rule, PriorityRule):
                assert rule.card_name in allowed, (
                    f"{entry.known_best} references {rule.card_name!r}, "
                    f"which is not on board {entry.key}"
                )


def test_wilson_interval_midpoint():
    lo, hi = wilson_interval(50, 100)
    assert 0.40 < lo < 0.42
    assert 0.58 < hi < 0.60


def test_wilson_interval_extremes():
    lo, hi = wilson_interval(10, 10)
    assert lo > 0.65
    assert hi > 0.99

    lo, hi = wilson_interval(0, 10)
    assert lo < 0.01
    assert hi < 0.35

    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_gap_points():
    assert gap_points(50.0) == 0.0
    assert gap_points(62.0) == 0.0
    assert gap_points(43.5) == pytest.approx(6.5)


def _outcome(**overrides):
    base = dict(
        board="smithy_bm",
        strategy_a="Double Smithy",
        strategy_b="Big Money",
        wins_a=140,
        games=200,
    )
    base.update(overrides)
    return MatchOutcome(**base)


def test_match_outcome_winrate_and_ci():
    outcome = _outcome()
    assert outcome.winrate_a == pytest.approx(70.0)
    lo, hi = outcome.ci_a
    assert 60.0 < lo < 70.0 < hi < 80.0


def test_render_sanity_report_shows_boards_and_verdicts():
    strong = _outcome()
    weak = _outcome(board="rebuild_duchy", strategy_a="Rebuild Rush", wins_a=90)
    text = render_sanity_report([strong, weak])
    assert "smithy_bm" in text
    assert "Double Smithy" in text
    assert "70.0" in text
    assert "PASS" in text
    assert "FAIL" in text


def test_render_evolve_report_includes_mean_gap():
    tied = _outcome(strategy_a="Champion", strategy_b="Double Smithy", wins_a=100)
    behind = _outcome(
        board="rebuild_duchy",
        strategy_a="Champion",
        strategy_b="Rebuild Rush",
        wins_a=80,
    )
    text = render_evolve_report([tied, behind])
    assert "Mean gap" in text
    # tied game: gap 0; behind: 40% -> gap 10; mean 5.0
    assert "5.0" in text


def test_match_outcome_roundtrips_seed_through_json(tmp_path):
    seeded = _outcome(seed=7)
    legacy = _outcome(board="witch_bm", strategy_b="Double Witch")
    path = tmp_path / "evolve.json"
    save_outcomes_json([seeded, legacy], path)
    loaded = load_outcomes_json(path)
    assert loaded == [seeded, legacy]
    assert loaded[0].seed == 7 and loaded[1].seed is None
    assert seeded.to_dict()["seed"] == 7


def test_summarize_by_board_groups_seeds_and_picks_interval():
    single = _outcome(board="witch_bm", strategy_b="Double Witch", wins_a=70, games=200)
    multi = [
        _outcome(strategy_b="Double Smithy", wins_a=w, games=200, seed=i)
        for i, w in enumerate((80, 90, 100, 110))
    ]
    summaries = summarize_by_board(multi[:2] + [single] + multi[2:])
    assert [s.board for s in summaries] == ["smithy_bm", "witch_bm"]

    smithy, witch = summaries
    assert smithy.seeds == 4
    assert smithy.winrates == pytest.approx([40.0, 45.0, 50.0, 55.0])
    assert smithy.mean_winrate == pytest.approx(47.5)
    assert smithy.stdev == pytest.approx(6.4549722)
    lo, hi = smithy.ci
    assert lo < 47.5 < hi and hi > 50.0  # t-interval straddles parity
    assert smithy.verdict == "UNRESOLVED (4 seeds)"
    assert smithy.gap == pytest.approx(2.5)

    assert witch.seeds == 1 and witch.ci == single.ci_a
    assert witch.verdict == "BEHIND"


def test_board_summary_verdicts_on_t_interval():
    ahead = BoardSummary("b", "k", [_outcome(wins_a=w, games=100, seed=i) for i, w in enumerate((70, 72, 68))])
    assert ahead.verdict == "BEATS KNOWN BEST"
    behind = BoardSummary("b", "k", [_outcome(wins_a=w, games=100, seed=i) for i, w in enumerate((30, 32, 28))])
    assert behind.verdict == "BEHIND"


def test_render_evolve_report_aggregates_seeds():
    outcomes = [
        _outcome(strategy_a="Champion", strategy_b="Double Smithy", wins_a=w, games=200, seed=i)
        for i, w in enumerate((80, 100, 120))
    ]
    text = render_evolve_report(outcomes)
    assert "| smithy_bm | Double Smithy | 3 | 200 | 0 | 0 | 50.0% | 10.0 |" in text
    assert "UNRESOLVED (3 seeds)" in text
    assert "Mean gap: 0.0" in text
    assert "Student-t interval over seeds" in text


def test_render_comparison_reports_welch_and_paired_gap():
    def arm(offset, seeds):
        outcomes = []
        for board, base in (("smithy_bm", 80), ("witch_bm", 60), ("wharf_bm", 90)):
            for seed in range(seeds):
                outcomes.append(
                    _outcome(board=board, strategy_b="Known", wins_a=base + offset + seed * 2, games=200, seed=seed)
                )
        return outcomes

    baseline = arm(0, 3)
    candidate = arm(20, 3)
    text = render_comparison(baseline, candidate, baseline_label="old", candidate_label="new")
    assert "| Board | old | new | Delta | Welch p | Verdict |" in text
    assert "+10.0pp" in text
    assert "new better" in text
    assert "Mean gap over 3 shared boards" in text
    assert "paired t over boards p = " in text

    single = render_comparison(arm(0, 1), arm(20, 1))
    assert "need >=2 seeds per arm" in single
    assert "Mean gap over 3 shared boards" in single


def test_evolve_and_evaluate_is_reproducible_from_seed(tmp_path):
    entry = entries_for_keys(["smithy_bm"])[0]
    kwargs = dict(
        confirm_games=4,
        log_folder=str(tmp_path / "battles"),
        population_size=3,
        generations=1,
        games_per_eval=2,
        hall_of_fame_size=0,
    )
    first, _, champion_a = evolve_and_evaluate(entry, seed=5, **kwargs)
    second, _, champion_b = evolve_and_evaluate(entry, seed=5, **kwargs)
    assert first.seed == 5 and first.games == 4
    assert first == second
    assert champion_a.gain_priority[0].card_name == champion_b.gain_priority[0].card_name
    assert len(champion_a.gain_priority) == len(champion_b.gain_priority)


def test_money_control_passes_on_copper_and_scores_late(loader):
    from tests.test_shared_card_tactics import make_state

    control = loader.get_strategy("Big Money Late Points")
    state, player = make_state()
    assert control.choose_gain(state, player, [get_card("Copper"), None]) is None
    choices = [get_card(c) for c in ("Gold", "Duchy", "Estate", "Silver")]
    for remaining, expected in ((5, "Gold"), (4, "Duchy"), (2, "Estate")):
        state.supply["Province"] = remaining
        assert control.choose_gain(state, player, choices).name == expected
        if remaining == 4:
            choices = [get_card("Estate"), get_card("Silver")]
    assert loader.get_strategy("Big Money").gain_priority[-1].card == "Copper"


def test_current_gardens_reference_takes_workshops_even_after_three(loader):
    from dominion.ai.gain_context import FreeGainContext
    from tests.test_shared_card_tactics import make_state

    reference = loader.get_strategy(entries_for_keys(["gardens_workshop"])[0].known_best)
    state, player = make_state(names=("Gardens", "Workshop"))
    player.deck = [get_card("Workshop") for _ in range(3)]
    choices = [get_card("Gardens"), get_card("Workshop")]
    assert reference.choose_gain(state, player, choices).name == "Workshop"
    context = FreeGainContext.build(state, player, "Workshop")
    assert reference.choose_free_gain(state, player, choices, context).name == "Workshop"


def test_calibration_comparison_excludes_changed_opponents():
    baseline = [_outcome(board="first_game", strategy_b="First Game Smithy Militia")]
    candidate = [_outcome(board="first_game", strategy_b="First Game Militia Market")]
    report = render_comparison(baseline, candidate)
    assert "Excluded boards with changed reference players: first_game" in report
    assert "Mean gap" not in report
