from html import escape

from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.reporting.board_pages import collect_rendered_boards
from dominion.reporting.catalog_pages import _available_board_cards
from dominion.reporting.optimal_coverage import (
    EARLIER_TESTS,
    REMOVALS,
    OTHER_GUIDES,
    NOTES,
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
            card == name and decisive
            for (_, card), (_, _, decisive) in REMOVALS.items()
        ):
            assert 'data-status="Covered"' in row
        elif any(card == name for _, card in purchases):
            assert 'data-status="Candidate"' in row
        else:
            assert 'data-status="Open"' in row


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
    assert REMOVALS["groundskeeper-margrave", "Monument"] == ("71.3%", 300, True)
    assert REMOVALS["kimberley", "Market Square"] == ("51.8%", 1000, False)
