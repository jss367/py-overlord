from concurrent.futures import ThreadPoolExecutor
import sqlite3


from dominion import search
from dominion.analysis.card_evidence import (
    board_key,
    confidence,
    observation,
    summarize,
    update,
)
from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION
from dominion.analysis.challenge_matches import Match
from dominion.boards.loader import BoardConfig
from scripts.card_notebook import imports
from scripts.study_card_purchases import tournament
from dominion.simulation.strategy_battle import StrategyBattle


def record(seed, score=1):
    return dict(
        board=str(seed),
        kind="Random",
        seed=seed,
        reference="Money",
        version=KNOWLEDGE_VERSION,
        cards=["Smithy"],
        targets=[],
        target=None,
        path="file:///test",
        tests=[dict(idea="A", stage="Screen", score=score, capped=0)],
    )


def test_confidence_moves_both_ways_and_separates_debt():
    assert confidence([1] * 9)["status"] == "Preliminary"
    assert confidence([1] * 20)["status"] == "Supported"
    assert confidence([1, 0] * 30)["status"] == "Inconclusive"
    assert confidence([0] * 20)["status"] == "Weakened"
    rows = [
        record(1),
        dict(record(1, 0), seed=2),
        record(3, 0),
        dict(record(4), kind="Debt"),
    ]
    rows += [
        dict(record(5), version=None),
        dict(record(6), kind="Manual"),
        dict(record(7), kind="Targeted"),
    ]
    capped = record(8)
    capped["tests"][0]["capped"] = 1
    rows.append(capped)
    rows[0]["tests"].append(dict(rows[0]["tests"][0], stage="Final", score=0))
    rows[0]["tests"].append(dict(rows[0]["tests"][0], score=0))
    result = summarize(rows)
    assert result["A", "Random"]["boards"] == 2
    assert result["A", "Random"]["score"] == 0.125
    assert result["A", "Debt"]["score"] == 1
    a, b = BoardConfig(["Village", "Smithy"]), BoardConfig(["Smithy", "Village"])
    assert board_key(a) == board_key(b)
    b.prophecy = "Panic"
    assert board_key(a) != board_key(b)


def test_concurrent_refresh_deduplicates_and_escapes(tmp_path):
    rows = [dict(record(i), reference="</script>") for i in (1, 2, 2)]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda r: update([r], tmp_path), rows))
    with sqlite3.connect(tmp_path / "observations.sqlite3") as db:
        assert db.execute("select count(*) from runs").fetchone() == (2,)
    html = (tmp_path / "index.html").read_text()
    assert html.count("</script>") == 1
    assert (tmp_path / "guides" / "city-quarter-and-chapel.html").exists()


def test_search_writes_notebook_and_reimports(tmp_path, monkeypatch):
    root = tmp_path / "notebook"
    monkeypatch.setenv("PY_OVERLORD_NOTEBOOK", str(root))

    def fake(battle, matchups, *, first_seed, pairs):
        return [Match((0.5,) * pairs, 0, 0, 0) for _ in matchups]

    monkeypatch.setattr(search, "play_matches", fake)
    folder = tmp_path / "run"
    search.run(
        "boards/baron_crossroads.txt",
        folder,
        blind=True,
        seed=12,
        search_games=1000,
        validation_pairs=100,
        sample="Random",
    )
    assert (root / "index.html").exists()
    rows = list(imports([folder]))
    assert any("Baron" in idea for idea, kind in summarize(rows) if kind == "Random")
    update(rows, root)
    with sqlite3.connect(root / "observations.sqlite3") as db:
        assert db.execute("select count(*) from runs").fetchone() == (1,)


def test_targeted_comparisons_do_not_affect_random_confidence(monkeypatch, tmp_path):
    from scripts import study_card_purchases as study

    def fake(battle, left, right, target, seed, pairs, **kwargs):
        return Match((0.5,) * pairs, 0, 0, 0), pairs

    monkeypatch.setattr(study, "match", fake)
    board = BoardConfig(["Chapel", "Village", "Smithy", "Witch", "Market"])
    with StrategyBattle(board_config=board, record=False) as battle:
        result = tournament(battle, "Chapel", 123)
    saved = observation(tmp_path / "summary.json", board, result)
    assert saved["tests"] and saved["target"] == "Chapel"
    assert not summarize([saved])


def test_held_out_scores_stay_out_of_confidence(tmp_path):
    result = dict(
        seed=1,
        card_knowledge_version=KNOWLEDGE_VERSION,
        target="Chapel",
        history=[],
        with_card="A",
        without="B",
        winner_idea="Thin",
        without_idea="Draw",
        direct=dict(win_share=0.75, capped=0, games=200),
        omission=dict(win_share=0.60, capped=0, games=200),
    )
    saved = observation(
        tmp_path / "summary.json", BoardConfig(["Chapel", "Smithy"]), result
    )
    assert [(t["idea"], t["stage"], t["score"]) for t in saved["tests"]] == [
        ("Thin", "Validation", 0.75),
        ("Thin", "Omission", 0.60),
        ("Draw", "Alternative", 0.25),
    ]
    assert not summarize([saved])
