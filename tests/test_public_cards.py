import json
from pathlib import Path
import sqlite3

import pytest

from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION
from dominion.reporting.board_pages import collect_rendered_boards
from dominion.reporting.card_pages import render_cards
from dominion.reporting.optimal_coverage import kingdom_cards
from dominion.reporting.strategy_links import card_filename
from scripts.export_card_results import aggregate, export


def test_public_snapshot_keeps_only_known_aggregates():
    private = "private-session-secret"
    row = dict(
        cards=["Chapel", private],
        targets=["Chapel"],
        version=KNOWLEDGE_VERSION,
        tests=[dict(idea=private, stage="Screen", score=1, capped=0)],
        board=private,
        winner=private,
        seed=113,
        path=private,
    )
    snapshot = aggregate(
        [
            dict(row, kind="Manual"),
            dict(row, kind="Random", path="file:///notebook-validation-20261226/1/index.html"),
            dict(row, kind="Random"),
            dict(row, kind="Debt", targets=[]),
            dict(
                row,
                kind="Targeted",
                target="Chapel",
                bought=120,
                validation=dict(win_share=0.6, games=200),
                omission=dict(win_share=0.7),
            ),
        ]
    )
    assert private not in json.dumps(snapshot)
    assert snapshot["totals"] == {"Random": 1, "Debt": 1, "Targeted": 1}
    assert snapshot["cards"]["Chapel"] == {
        "Random": 1,
        "Random selected": 1,
        "Debt": 1,
        "Debt selected": 0,
        "targeted": dict(runs=1, bought=120, games=200, alternative=0.6, omission=0.7),
    }


def test_export_is_repeatable_and_rejects_smaller_samples(tmp_path):
    database = tmp_path / "local.sqlite3"
    output = tmp_path / "aggregate.json"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE runs (identity INTEGER, data TEXT)")
        row = json.dumps(
            dict(kind="Random", cards=["Village"], targets=[], version=None)
        )
        db.executemany("INSERT INTO runs VALUES (?,?)", [(1, row), (2, row)])
    assert export(database, output)
    original = output.read_bytes()
    assert not export(database, output)
    with sqlite3.connect(database) as db:
        db.execute("DELETE FROM runs WHERE identity=1")
    with pytest.raises(ValueError, match="fewer"):
        export(database, output)
    assert output.read_bytes() == original


def test_card_navigation_and_privacy(tmp_path):
    paths = render_cards(tmp_path, [])
    names = kingdom_cards()
    assert len(paths) == len(names) + 2
    index = (tmp_path / "index.html").read_text()
    for name in names:
        file = card_filename(name)
        assert f'href="{file}"' in index
        html = (tmp_path / file).read_text()
        assert "file://" not in html and "/Users/" not in html
    assert "8 Debt" in (tmp_path / "city-quarter.html").read_text()
    assert "1 Potion" in (tmp_path / "alchemist.html").read_text()
    assert "Retired" in (tmp_path / "great-hall.html").read_text()
    assert (
        'href="../strategies/city-quarter-and-chapel.html"'
        in (tmp_path / "chapel.html").read_text()
    )
    assert "cards/index.html" in Path("reports/index.html").read_text()


def test_card_pages_list_boards_with_shared_pile_members(tmp_path):
    boards = collect_rendered_boards(paths=[Path("boards/kolkata.txt")])
    assert "Knights" in boards[0].config.kingdom_cards
    render_cards(tmp_path, boards)
    link = 'href="../boards/' + boards[0].page_path.as_posix() + '"'
    for page in ("dame-anna.html", "sir-martin.html"):
        assert link in (tmp_path / page).read_text()
