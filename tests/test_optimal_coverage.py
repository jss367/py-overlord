from html import escape
import json
from pathlib import Path

import pytest

from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.reporting.board_pages import collect_rendered_boards
from dominion.reporting.catalog_pages import _available_board_cards
from dominion.reporting.optimal_coverage import (
    EARLIER_TESTS,
    NOTES,
    OTHER_GUIDES,
    REMOVALS,
    RemovalTest,
    STUDIES,
    kingdom_cards,
    render_coverage,
)
from dominion.reporting.strategy_pages import (
    CURATED_STRATEGY_GUIDES,
    collect_rendered_strategies,
)
from dominion.strategy.strategy_loader import StrategyLoader


def test_individual_kingdom_cards_only():
    names = kingdom_cards()
    assert {"Dame Anna", "Fortune", "King's Castle", "Ambassador", "Peasant"} <= names
    assert not names.intersection(
        {
            "Knights",
            "Castles",
            "Silver",
            "Potion",
            "Horse",
            "Teacher",
            "Hovel",
            "Lucky Coin",
            "Abandoned Mine",
            "Ruined Village",
            "Bag of Gold",
            "Prize Goat",
            "Imp",
        }
    )


def test_studies_match_catalog_and_only_decisive_current_tests_count():
    boards = collect_rendered_boards()
    available = {
        b.page_path.with_suffix("").as_posix(): _available_board_cards(b)
        for b in boards
    }
    strategies = {s.slug for s in collect_rendered_strategies(StrategyLoader())}
    guides = {g.filename for g in CURATED_STRATEGY_GUIDES}
    purchases = set()
    for study in STUDIES:
        assert study.guide.split("#")[0] in guides
        assert study.strategy is None or study.strategy in strategies
        assert set(study.purchases) <= available[study.board] & kingdom_cards()
        purchases.update((study.board, name) for name in study.purchases)
        if study.earlier_guide:
            assert study.earlier_guide in guides
    assert REMOVALS.keys() | EARLIER_TESTS.keys() | NOTES.keys() <= purchases
    assert not EARLIER_TESTS.keys() & REMOVALS.keys()

    html = render_coverage(boards, available, strategies)
    assert "checked> Hide retired cards" in html
    assert (
        f"of {len(kingdom_cards() - SECOND_EDITION_REMOVED_CARDS)} current cards covered"
        in html
    )
    rows = html.split("<tbody>")[1].split("</tbody>")[0].split("</tr>")
    for name in kingdom_cards():
        (row,) = [r for r in rows if f"<span>{escape(name)}</span>" in r]
        assert (" hidden" in row.split(">")[0]) == (
            name in SECOND_EDITION_REMOVED_CARDS
        )
        if any(
            card == name and result.qualifies
            for (_, card), result in REMOVALS.items()
        ):
            assert 'data-status="Covered"' in row
        elif any(card == name for _, card in purchases):
            assert 'data-status="Candidate"' in row
        else:
            assert 'data-status="Open"' in row


def test_coverage_uses_independent_pairs_and_all_comparisons():
    assert RemovalTest(150, 189, 1, 9).qualifies
    assert not RemovalTest(150, 189, 0, 9).qualifies
    assert RemovalTest(150, 181, 0, 1).qualifies
    assert not RemovalTest(150, 181, 0, 9).qualifies
    assert not RemovalTest(150, 0, 300, 1).qualifies
    with pytest.raises(ValueError):
        RemovalTest(150, 300, 1, 1)


def test_jerusalem_outcomes_match_published_experiment():
    data = json.loads(Path("scripts/data/jerusalem_ablation_summary.json").read_text())
    covered = set()
    for (board, card), result in REMOVALS.items():
        if board != "jerusalem":
            continue
        key = card.lower().replace(" ", "_")
        row, = [r for r in data["results"] if r["a"][key] and not r["b"][key]
                and r["a"]["potion"] == r["b"]["potion"]]
        assert result.games == row["games"]
        assert result.wins == row["wins"]
        assert result.ties == row["ties"]
        assert result.comparisons == len(data["results"])
        if result.qualifies:
            covered.add(card)
    assert covered == {"Scrying Pool", "Fortress", "Ambassador", "Goons"}


def test_every_guide_reviewed_once_as_purchase_source_or_background():
    sources = {s.guide.split("#")[0] for s in STUDIES}
    background = [name for group in OTHER_GUIDES.values() for name in group]
    assert len(background) == len(set(background))
    assert sources.isdisjoint(background)
    assert sources.union(background) == {g.filename for g in CURATED_STRATEGY_GUIDES}


def test_coverage_uses_current_purchases_and_preserves_earlier_results():
    studies = {study.board: study for study in STUDIES}
    assert "City Quarter" not in studies["tea-house-kind-emperor"].purchases
    assert "Butcher" not in studies["butcher-sentry"].purchases
    assert studies["minion-courtier"].purchases == ("Courtier",)
    assert ("suzhou", "Groundskeeper") in EARLIER_TESTS
    assert ("collection-imperial-envoy", "Swindler") not in REMOVALS
    assert "still allowed" in NOTES["collection-imperial-envoy", "Swindler"]
    assert REMOVALS["groundskeeper-margrave", "Monument"] == RemovalTest(150, 214, 0, 7)
    assert REMOVALS["kimberley", "Market Square"] == RemovalTest(500, 518, 0, 28)


def test_other_removal_tests_match_final_validation_records():
    data = Path("scripts/data")
    monument = json.loads((data / "groundskeeper_margrave_validation.json").read_text())["opponents"]
    kimberley = json.loads(Path("docs/analysis/kimberley_final.json").read_text())
    kitsune = json.loads((data / "recruiter_kitsune_validation.json").read_text())["results"]
    for board, card, rows, index in (
        ("groundskeeper-margrave", "Monument", monument, 2),
        ("kimberley", "Mine", kimberley, 8),
        ("kimberley", "Priest", kimberley, 12),
        ("kimberley", "Market Square", kimberley, 14),
        ("recruiter-kitsune", "Inventor", kitsune, 8),
        ("recruiter-kitsune", "Kitsune", kitsune, 9),
    ):
        row = rows[index]
        totals = row.get("totals", row)
        result = REMOVALS[board, card]
        assert result.games == row["games"]
        assert result.wins == totals["wins"]
        assert result.ties == totals["ties"]
        assert result.comparisons == len(rows)

    # The published guide also includes two removal rows beyond the saved JSON.
    guide = Path("dominion/reporting/curated_strategy_guides/collection-swindler-strategy-guide.html")
    source = guide.read_text()
    result = REMOVALS["collection-imperial-envoy", "Collection"]
    assert f"{result.wins} / {result.ties} / {result.games - result.wins - result.ties}" in source
    assert result.comparisons == 16
