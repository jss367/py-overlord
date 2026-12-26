"""Feedback, budget and export checks for local deck refinement."""

import random
import runpy

import pytest

from dominion import search
from dominion.analysis import adaptive_refinement as adaptive
from dominion.analysis.challenge_matches import Match
from dominion.analysis.challengers import Candidate, refinements
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.simulation.adversarial_league import genome_signature
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from tests.test_shared_card_tactics import make_state


def _candidate(n):
    player = EnhancedStrategy()
    player.gain_priority = [
        PriorityRule("Silver", PriorityRule.max_in_deck("Silver", n))
    ]
    return Candidate("test", str(n), player)


def _match(share, capped=0):
    return Match((share,) * 10, 0, 0, capped)


def test_followups_track_the_winning_branch_and_skip_previous_rules(monkeypatch):
    parents = [_candidate(1), _candidate(2)]
    edits = []

    def propose(board, parent, rng):
        edits.append(parent.label)
        yield _candidate(0)  # Previously tried outside the finalists.
        yield _candidate(1)  # A parent.
        for i in range(8):
            yield _candidate(int(parent.label) * 10 + i)

    monkeypatch.setattr(adaptive, "variants", propose)

    def play(name, matches, pairs):
        if name == "Explore":
            assert [c.label for c, _ in matches] == [
                "10",
                "11",
                "12",
                "13",
                "14",
                "20",
                "21",
                "22",
            ]
            return [
                _match(1, 1),
                _match(0.6),
                *[_match(0.45)] * 4,
                _match(0.8),
                _match(0.5),
            ]
        assert name == "Develop"
        assert [(c.label, p.label) for c, p in matches] == [
            ("21", "2"),
            ("11", "1"),
            ("210", "2"),
            ("211", "2"),
        ]
        return [_match(0.45), _match(0.50), _match(0.75), _match(0.90, 1)]

    best, report = adaptive.refine_finalists(
        BoardConfig([]), parents, [*parents, _candidate(0)], play, 3, random.Random(1)
    )
    assert edits == ["1", "2", "21"]
    assert best.label == report["advanced"] == "210"
    assert report["parent"] == "2"
    assert report["descendants"] == ["210", "211"]


@pytest.mark.parametrize("first", [0.5, 0.75])
def test_no_seat_without_a_complete_followup_win(monkeypatch, first):
    parent = _candidate(1)
    monkeypatch.setattr(adaptive, "variants", lambda *args: iter([_candidate(2)]))
    stages = []

    def play(name, matches, pairs):
        stages.append(name)
        return [_match(first if name == "Explore" else 0.5)]

    winner, report = adaptive.refine_finalists(None, [parent], [parent], play, 1, None)
    assert winner is None and report["advanced"] is None
    assert stages == ["Explore", "Develop"]
    assert adaptive.refine_finalists(
        None, [parent], [parent, _candidate(2)], None, 1, None
    ) == (None, None)


def test_engine_edits_keep_gains_and_tactics_in_sync_on_export(tmp_path):
    board = load_board("boards/oslo.txt")
    parent = next(
        c for c in refinements(board, [], random.Random(1)) if "4 Colonies" in c.label
    )
    signature = genome_signature(parent.player)
    children = list(adaptive.variants(board, parent, random.Random(1)))
    denser = next(
        c for c in children if ("Magnate", 9) in c.player.balanced_gain_targets
    )
    goals = dict(denser.player.balanced_gain_targets)
    assert goals == {"Magnate": 9, "Workers' Village": 9}
    assert all(
        t.copies == goals[t.card]
        for t in denser.engine.build_targets
        if t.card in goals
    )
    assert denser.player.protected_multipliers == ["King's Court"]
    earlier = next(c for c in children if "3 Colonies" in c.label)
    saved = search.save_strategy_as_python(
        earlier.player, tmp_path / "tuned.py", clean_for_publication=False
    )
    assert genome_signature(saved) == genome_signature(earlier.player)
    state, me = make_state(saved, board.kingdom_cards)
    state.setup_card_cost_reduction = 1
    me.coins, me.buys = 30, 3
    colony = get_card("Colony")
    assert saved.choose_gain(state, me, [colony]) is colony
    assert parent.player.choose_gain(state, me, [colony]) is None
    assert genome_signature(parent.player) == signature
    assert parent.engine.greening.colony_min_copies == 4


@pytest.mark.parametrize("games", [1000, 3002])
def test_adaptive_seat_keeps_original_field_budget_and_independent_validation(
    tmp_path, monkeypatch, games
):
    seed = 123
    base = search.run_seed_base(seed)
    child = None

    def play(battle, matchups, *, first_seed, pairs):
        nonlocal child
        slot = (first_seed - base) // 1_000_000
        if slot == 5 and child is None:
            child = genome_signature(matchups[0][0])

        def share(a, b):
            if genome_signature(a) == child:
                return 0.9
            if genome_signature(b) == child:
                return 0.1
            return 0.5

        return [Match((share(a, b),) * pairs, 0, 0, 0) for a, b in matchups]

    monkeypatch.setattr(search, "play_matches", play)
    config = dict(blind=True, seed=seed, search_games=games, validation_pairs=100)
    board = "boards/suzhou.txt"
    fixed = search.run(board, tmp_path / "old", fixed_refinement=True, **config)
    record = search.run(board, tmp_path / "new", **config)
    assert fixed["refinement"] is None and not fixed["adaptive"]
    assert fixed["stages"][:3] == record["stages"][:3]
    for run in (fixed, record):
        assert run["search_games"] == games
        assert sum(m["games"] for s in run["stages"] for m in s["matches"]) == games
    stages = {s["stage"]: s for s in record["stages"]}
    assert list(stages) == [
        "Screen",
        "Refine",
        "Rivals",
        "Explore",
        "Develop",
        "Final",
        "Cross-play",
    ]
    assert {s["first_seed"] for s in stages.values()} == {
        base + i * 1_000_000 for i in range(7)
    }
    assert record["validation_seed"] == base + 9_000_000
    assert len(stages["Cross-play"]["matches"]) == 15
    finalists = [m["left"] for m in stages["Final"]["matches"]]
    assert finalists[:-1] == [m["left"] for m in fixed["stages"][-2]["matches"]]
    assert (
        record["promoted"]
        and record["challenger"] == finalists[-1] == record["refinement"]["advanced"]
    )
    saved = runpy.run_path(str(tmp_path / "new/strategy.py"))["create_recommendation"]()
    assert genome_signature(saved) == child
    page = (tmp_path / "new/index.html").read_text()
    assert "How the search refined the finalists" in page
    assert "This variation won the final round" in page
    assert "Retest" in page
    assert "How the search refined" not in (tmp_path / "old/index.html").read_text()


def test_spare_buy_can_win_a_seat_without_displacing_silver(tmp_path):
    from dominion.analysis.challengers import _money

    board = load_board("boards/baron_crossroads.txt")
    parent = _money(board, "Laboratory", 2, False, support="Baron")
    original = genome_signature(parent.player)
    explored = []

    def stage(name, matches, pairs):
        if name == "Explore":
            explored.extend(c.label for c, _ in matches)
        return [
            _match(0.75 if "3 Crossroads after Silver" in c.label else 0.4)
            for c, _ in matches
        ]

    winner, _ = adaptive.refine_finalists(
        board, [parent], [parent], stage, 10, random.Random(1)
    )
    assert len(explored) == 8
    assert genome_signature(parent.player) == original
    player = search.save_strategy_as_python(
        winner.player, tmp_path / "spare.py", clean_for_publication=False
    )
    assert [r.card for r in player.action_priority] == [
        "Laboratory",
        "Crossroads",
        "Baron",
    ]
    assert [r.card for r in player.free_gain_priority] == [
        r.card for r in parent.player.free_gain_priority
    ]
    state, me = make_state(player, board.kingdom_cards + ["Province"])
    crossroads, silver, baron = map(get_card, ("Crossroads", "Silver", "Baron"))
    assert player.choose_gain(state, me, [crossroads, silver, baron]) is baron
    assert player.choose_gain(state, me, [crossroads, silver]) is silver
    assert player.choose_gain(state, me, [crossroads]) is crossroads
    me.hand = [get_card("Crossroads") for _ in range(3)]
    assert player.choose_gain(state, me, [crossroads]) is None

    explored.clear()
    adaptive.refine_finalists(
        board, [parent], [parent], stage, 10, random.Random(1), spare_buys=False
    )
    assert not any("after Silver" in label for label in explored)


def test_spare_support_requires_an_extra_buy_and_works_on_other_boards():
    from dominion.analysis.challengers import _money

    board = BoardConfig(
        ["Market", "Smithy", "Moat", "Village", "Engineer", "University"]
    )
    for focus, expected in (("Market", ["Moat"]), ("Smithy", [])):
        parent = _money(board, focus, 1, False)
        proposals = adaptive._support_variants(board, parent, spare=True)
        assert [c.player.gain_priority[-1].card for c in proposals] == expected


@pytest.mark.parametrize(
    "available, expected",
    [
        ((10, 10, 10), [3, 3, 2]),
        ((1, 10, 10), [1, 5, 2]),
        ((10, 10, 0), [5, 3, 0]),
    ],
)
def test_three_parent_quotas_and_redistribution(monkeypatch, available, expected):
    parents = [_candidate(i) for i in (1, 2, 3)]

    def propose(board, parent, rng):
        n = int(parent.label)
        for i in range(available[n - 1]):
            yield _candidate(n * 10 + i)

    def play(name, matches, pairs):
        assert name == "Explore"
        assert [sum(p is parent for _, p in matches) for parent in parents] == expected
        return [_match(0.4)] * len(matches)

    monkeypatch.setattr(adaptive, "variants", propose)
    winner, report = adaptive.refine_finalists(
        BoardConfig([]), parents, parents, play, 2, random.Random(0)
    )
    assert winner is None and report["parents"] == ["1", "2", "3"]


def test_near_ties_favor_distinct_kingdom_targets():
    from dominion.analysis.blind_playoff import refinement_parents
    from dominion.analysis.challengers import _money

    board = load_board("boards/baron_crossroads.txt")
    smithy = _money(board, "Smithy", 2, False)
    similar = _money(board, "Smithy", 2, False, support="Distant Lands")
    cap_change = _money(board, "Smithy", 1, True)
    other = _money(board, "Baron", 2, False, support="Laboratory")
    ranked = [(smithy, 0.5804), (similar, 0.5753), (cap_change, 0.574), (other, 0.5711)]
    assert refinement_parents(ranked) == [smithy, other, similar]
    assert refinement_parents(ranked[:-1] + [(other, 0.55)]) == [smithy, similar, other]
    assert refinement_parents([]) == []


def test_purchase_diversity_keeps_leaders_then_prefers_new_targets():
    from dominion.analysis.challengers import _money

    board = load_board("boards/baron_crossroads.txt")
    first = _money(board, "Smithy", 2, False)
    second = _money(board, "Smithy", 2, False, support="Distant Lands")
    partial = _money(board, "Smithy", 2, False, support="Village")
    different = _money(board, "Baron", 2, False, support="Laboratory")
    later = _money(board, "Merchant", 1, False)
    candidates = [first, second, partial, different, later]
    assert adaptive.purchase_parents(candidates) == [first, second, different]
    assert adaptive.purchase_parents([first, second, first]) == [first, second]


def test_third_purchase_plan_gets_two_trials_and_can_advance(monkeypatch):
    parents = [_candidate(i) for i in (1, 2, 3)]
    for parent, name in zip(parents, ["Village", "Market", "Laboratory"]):
        parent.player.gain_priority.append(PriorityRule(name))

    def proposals(board, parent, rng):
        for i in range(1, 9):
            yield _candidate(int(parent.label) * 10 + i)

    monkeypatch.setattr(adaptive, "variants", proposals)

    def play(name, matches, pairs):
        if name == "Explore":
            assert [p.label for _, p in matches] == list("11112233")
        return [_match(0.8 if child.label == "31" else 0.4) for child, _ in matches]

    winner, report = adaptive.refine_finalists(
        BoardConfig([]),
        parents,
        parents,
        play,
        3,
        random.Random(1),
        novel_purchases=True,
    )
    assert report["parent"] == "3"
    assert winner.label == "31"


@pytest.mark.parametrize(
    "share, capped, enabled, retry",
    [
        (0.48, 0, True, True),
        (0.479, 0, True, False),
        (0.5, 1, True, False),
        (0.5, 0, False, False),
    ],
)
def test_only_best_complete_near_tie_can_earn_a_seat(
    monkeypatch, share, capped, enabled, retry
):
    parent = _candidate(1)

    def propose(board, root, rng):
        assert root is parent
        yield _candidate(2)
        yield _candidate(3)

    def play(name, matches, pairs):
        if name == "Explore":
            return [_match(share, capped), _match(0.47)]
        assert [(c.label, p.label) for c, p in matches] == [("2", "1")]
        return [_match(0.55)]

    monkeypatch.setattr(adaptive, "variants", propose)
    winner, report = adaptive.refine_finalists(
        None, [parent], [parent], play, 2, None, near_ties=enabled
    )
    assert (winner is not None) == retry
    assert report.get("near_tie") == ("2" if retry else None)
    assert report["descendants"] == []


def test_near_tie_fills_only_one_open_retest_slot(monkeypatch):
    parent = _candidate(1)

    def propose(board, root, rng):
        if root is parent:
            yield from map(_candidate, (2, 3, 4))

    def play(name, matches, pairs):
        if name == "Explore":
            return [_match(0.49), _match(0.5), _match(0.6)]
        assert [c.label for c, _ in matches] == ["4", "3"]
        return [_match(0.5), _match(0.6)]

    monkeypatch.setattr(adaptive, "variants", propose)
    winner, report = adaptive.refine_finalists(None, [parent], [parent], play, 2, None)
    assert winner.label == report["near_tie"] == "3"
