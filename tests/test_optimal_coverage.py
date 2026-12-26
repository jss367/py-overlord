from html import escape

from dominion.reporting.board_pages import collect_rendered_boards
from dominion.reporting.catalog_pages import _available_board_cards
from dominion.reporting.optimal_coverage import (
    EARLIER_TESTS,
    REMOVALS,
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
    assert REMOVALS.keys() | EARLIER_TESTS.keys() <= purchases
    assert not EARLIER_TESTS.keys() & REMOVALS.keys()

    html = render_coverage(boards, available, strategies)
    rows = html.split("<tbody>")[1].split("</tbody>")[0].split("</tr>")
    for name in kingdom_cards():
        (row,) = [r for r in rows if f"<span>{escape(name)}</span>" in r]
        if any(
            card == name and decisive
            for (_, card), (_, _, decisive) in REMOVALS.items()
        ):
            assert 'data-status="Covered"' in row
        elif any(card == name for _, card in purchases):
            assert 'data-status="Candidate"' in row
        else:
            assert 'data-status="Open"' in row
