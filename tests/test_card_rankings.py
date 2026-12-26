import json
import sys

import pytest

from dominion.reporting.card_rankings import catalog_report, interval, scores
from scripts import search_random_kingdoms as batch


def test_lift_excludes_self_and_other_prices_and_counts_boards_once():
    boards = [
        (str(i), "", ["Market", "Village"], ["Market"] if i < 3 else [])
        for i in range(10)
    ]
    boards.extend(
        [
            ("a", "", ["Laboratory"] * 2, ["Laboratory"]),
            ("b", "", ["Laboratory"], ["Laboratory"]),
        ]
    )
    rows = {row[0]: row for row in scores(boards)}
    assert rows["Laboratory"][2:] == (2, 0.3, 10, pytest.approx(0.2))
    assert rows["Market"][-1] is None
    assert rows["Village"][-1] is None
    assert interval(3, 3)[0] == pytest.approx(0.4385, abs=0.001)
    assert interval(0, 3)[1] == pytest.approx(0.5615, abs=0.001)


def test_partial_catalog_only_uses_reviewed_boards():
    html = catalog_report({"kimberley": {"Mine", "Bank", "Copper"}, "other": {"Witch"}})
    assert "1 boards · 2 cards observed" in html
    assert "kimberley-mine-engine-strategy-guide.html" in html
    assert "1 / 1" in html and "0 / 1" in html


def test_random_board_pool_and_checkpoint(tmp_path, monkeypatch):
    names = batch.pool()
    assert names == sorted(set(names))
    assert {"Laboratory", "Village"} <= set(names)
    assert not {
        "Copper",
        "Knights",
        "Dame Anna",
        "Teacher",
        "Goons",
        "Riverboat",
        "Horse",
        "Scrying Pool",
        "Catapult",
        "Fortune",
        "Pixie",
    } & set(names)

    def search(board, folder, **kwargs):
        assert kwargs["blind"] and kwargs["validation_pairs"] == 100
        (folder / "strategy.py").write_text("""
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
def create_recommendation():
    p = EnhancedStrategy()
    p.gain_priority = [PriorityRule('Laboratory'), PriorityRule('Gold')]
    p.free_gain_priority = [PriorityRule('Village')]
    return p
""")
        return dict(
            challenger="Draw",
            promoted=True,
            validation={"games": 200},
            search_games=1000,
        )

    monkeypatch.setattr(batch, "run", search)
    monkeypatch.setenv("PY_OVERLORD_RECORD", "0")
    row = batch.search(tmp_path / "1", ["Laboratory", "Village"], 1)
    assert row["targets"] == ["Laboratory"]
    assert json.loads((tmp_path / "1/summary.json").read_text()) == row
    monkeypatch.setattr(
        sys,
        "argv",
        ["batch", str(tmp_path), "--seed", "1", "--boards", "1", "--report-only"],
    )
    batch.main()
    report = (tmp_path / "ranking.html").read_text()
    assert "1,200 games" in report and 'href="1/index.html"' in report


def test_failed_boards_are_reported_and_replaced_once(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(batch, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(
        sys, "argv", ["batch", str(tmp_path), "--seed", "5", "--boards", "1"]
    )
    attempts = []

    def search(folder, cards, seed):
        attempts.append(seed)
        if seed == 5:
            raise RuntimeError("bad pile")
        folder.mkdir()
        row = dict(cards=cards, targets=[], games=1200, promoted=False)
        batch.write_json(folder / "summary.json", row)
        return row

    monkeypatch.setattr(batch, "search", search)
    batch.main()
    batch.main()
    assert attempts == [5, 6]
    assert "bad pile" in (tmp_path / "5/error.txt").read_text()
    report = (tmp_path / "ranking.html").read_text()
    assert 'href="5/error.txt"' in report
    assert "1 of 1 random kingdoms" in report
    assert 'href="6/index.html"' in report


def test_simulation_report_uses_only_random_counts_and_links_public_evidence():
    from dominion.reporting.card_rankings import simulation_report

    html = simulation_report({
        "updated": "2026-12-26",
        "totals": {"Random": 12, "Debt": 42},
        "cards": {
            "Market": {"Random": 10, "Random selected": 3, "Debt": 42},
            "Laboratory": {"Random": 2, "Random selected": 2},
            "Daimyo": {"Debt": 42},
        },
    })
    assert "12 boards · 2 cards observed" in html
    assert "Daimyo" not in html
    assert 'href="../cards/laboratory.html"' in html
    assert "2 / 2" in html and "+20.0" in html
    assert "manifest.json" not in html and "error.txt" not in html
