"""Rivals must be discovered during selection and judged on fresh games."""

import json
from dataclasses import replace

import pytest

from dominion import search
from dominion.analysis.blind_playoff import contenders, select_with_rivals
from dominion.analysis.challengers import Candidate
from dominion.analysis.challenge_matches import Match
from dominion.analysis.deck_plans import DeckPlan
from scripts import benchmark_blind_search as benchmark


def match(share, capped=0):
    return Match((share,) * 10, 0, 0, capped)


def candidate(name, plan=None):
    return Candidate(plan.family if plan else "money", name, None, plan=plan)


def test_distinct_gain_order_survives_a_crowd_of_caps_and_can_win():
    rush = DeckPlan(
        "Pile rush", (("Workshop", 10),), gains=(("Workshop", 10), ("Gardens", 0))
    )
    counter = replace(rush, gains=rush.gains[::-1])
    ranked = [
        (candidate(f"leader {i}", replace(rush, build=(("Workshop", i),))), match(0.9))
        for i in range(1, 17)
    ]
    answer = candidate("counter", counter)
    ranked.append((answer, match(0.55)))
    assert len(contenders(ranked)) == 14
    assert answer in [c for c, _ in contenders(ranked)]
    stages = []

    def play(name, matches, pairs):
        stages.append((name, len(matches)))
        assert all(a is not b for a, b in matches)
        if name == "Final":
            return [match(0.65 if a is answer else 0.90) for a, _ in matches]
        return [
            match(0.9 if a is answer else 0.1 if b is answer else 0.5)
            for a, b in matches
        ]

    winner, report = select_with_rivals(ranked, candidate("control"), play, 1)
    assert winner is answer
    assert report["rivals"] == ["leader 1", "counter"]
    assert stages == [("Rivals", 25), ("Final", 5), ("Cross-play", 10)]
    assert report["standings"][0]["score"] == pytest.approx((0.85 + 0.775) / 2)
    assert report["standings"][0]["opponents"][0]["label"] == "control"


@pytest.mark.parametrize(
    ("money", "capped", "winner"), [(0.7, 0, "B"), (0.45, 0, "A"), (0.7, 1, "A")]
)
def test_hard_matchups_matter_but_do_not_override_safety_checks(money, capped, winner):
    ranked = [(candidate(k), match(0.7)) for k in "ABCDE"]

    def play(name, matches, pairs):
        def result(a, b):
            if name == "Rivals":
                return match(0.5)
            if name == "Final":
                return match(1 if a == "A" else money if a == "B" else 0.5)
            if (a, b) == ("A", "B"):
                return match(0.1)
            if a == "A":
                return match(1)
            if a == "B":
                return match(0.7, capped)
            return match(0.5)

        return [result(a.label, b.label) for a, b in matches]

    best, report = select_with_rivals(ranked, candidate("control"), play, 1)
    scores = {s["label"]: s for s in report["standings"]}
    assert scores["A"]["mean"] > scores["B"]["mean"]
    assert scores["A"]["score"] == pytest.approx((0.82 + 0.55) / 2)
    assert scores["B"]["complete"] == (not capped)
    assert best.label == winner


def test_capped_games_score_zero_from_either_seat():
    assert match(0.45, capped=2).opponent_share == pytest.approx(0.45)


def test_automatic_money_fallback_uses_rivals_and_previous_ranking_is_replayable(
    tmp_path, monkeypatch
):
    def play(battle, matchups, *, first_seed, pairs):
        return [Match((0.5,) * pairs, 0, 0, 0) for _ in matchups]

    monkeypatch.setattr(search, "library_players", lambda _: [])
    monkeypatch.setattr(search, "play_matches", play)
    board = "boards/calibration/gardens_workshop.txt"
    current = search.run(board, tmp_path / "new", pairs=1, validation_pairs=100)
    previous = search.run(
        board,
        tmp_path / "previous",
        pairs=1,
        blind=True,
        money_shortlist=True,
        validation_pairs=100,
    )
    assert current["stages"][:2] == previous["stages"][:2]
    assert current["stages"][2]["stage"] == "Rivals"
    assert previous["stages"][2]["stage"] == "Shortlist"
    assert previous["playoff"] is None
    assert current["playoff"]["standings"][0]["label"] == current["challenger"]
    assert "How the finalists ranked" in (tmp_path / "new/index.html").read_text()
    assert not current["promoted"]
    for kwargs in ({}, {"classic": True, "blind": True}):
        with pytest.raises(ValueError, match="money-shortlist"):
            search.run(board, tmp_path, money_shortlist=True, **kwargs)


@pytest.mark.parametrize(
    "methods",
    [
        benchmark.EVALUATORS, benchmark.GENERATORS, benchmark.REFINEMENT,
        benchmark.DRAW, benchmark.SCORING,
    ],
)
def test_comparison_requires_identical_opening_rounds_and_tests_direct_match(
    tmp_path, monkeypatch, methods
):
    cases = benchmark.CASES[:1]
    seen = set()

    def simulate(battle, matchups, *, first_seed, pairs):
        seen.add(first_seed)
        return [Match((0.5,) * pairs, 0, 0, 0) for _ in matchups]

    monkeypatch.setattr(search, "play_matches", simulate)
    for method in methods:
        benchmark.train(tmp_path, method, 1, 71, 3000, 100, cases=cases)

    def evaluate(battle, matchups, *, first_seed, pairs):
        (earlier, expert), (new, other), (a, b) = matchups
        assert expert is other and new is a and earlier is b
        assert first_seed not in seen
        return [Match((x,) * pairs, 0, 0, 0) for x in (0.25, 0.75, 0.6)]

    monkeypatch.setattr(benchmark, "play_matches", evaluate)

    def compare():
        benchmark.evaluate(
            tmp_path, 1, 71, 3000, 100, 150, cases=cases, methods=methods
        )

    compare()
    row = json.loads((tmp_path / "summary.json").read_text())["results"][0]
    assert row[f"{methods[1]}_vs_{methods[0]}"]["win_share"] == pytest.approx(0.6)
    assert row["change_interval"] == [0.5, 0.5]
    path = tmp_path / methods[1] / "suzhou/result.json"
    if methods in (benchmark.GENERATORS, benchmark.DRAW):
        assert row["added_candidates"] > 0
        original = path.read_text()
        record = json.loads(original)
        record["stages"][1]["matches"].pop(0)
        path.write_text(json.dumps(record))
        with pytest.raises(ValueError, match="Missing original refinements"):
            compare()
        path.write_text(original)
    record = json.loads(path.read_text())
    if methods == benchmark.REFINEMENT:
        assert row["trials"][0]["stage"] == "Explore"
        assert row["refinement"]["advanced"] is None
        original = path.read_text()
        record["stages"][-2]["matches"].pop()
        path.write_text(json.dumps(record))
        with pytest.raises(ValueError, match="Different original finalists"):
            compare()
        path.write_text(original)
        record = json.loads(original)
    stage = 2 if methods in (benchmark.REFINEMENT, benchmark.SCORING) else 0
    record["stages"][stage]["first_seed"] += 1
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="Different opening rounds"):
        compare()


def test_parents_follow_rival_results_and_keep_distinct_approaches():
    # After the money screen A and B lead the same family. D and E turn
    # out to be the strongest against the rivals, with the same approach.
    decks = [candidate(label) for label in "ABCDE"]
    for c, focus in zip(
        decks, ("money", "money", "other", "engine", "engine"), strict=True
    ):
        c.focal = focus
    ranked = [(c, match(0.85 - 0.01 * i)) for i, c in enumerate(decks)]
    seen = []

    def play(name, matches, pairs):
        if name == "Rivals":
            return [match(0.1 if b.label in ("D", "E") else 0.5) for a, b in matches]
        return [match(0.5) for _ in matches]

    def adapt(parents):
        seen.extend(p.label for p in parents)
        return candidate("extra")

    original, report = select_with_rivals(
        ranked, candidate("control"), play, 1, adapt=adapt
    )
    assert seen[0] == "D" and "E" not in seen
    assert len(report["standings"]) == 6
    assert original is decks[0]
