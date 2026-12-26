"""Build linked static pages for all registered strategies and boards."""

from dataclasses import replace
from html import escape
import json
import os
from pathlib import Path
from typing import Iterable

from dominion.cards.allies._split_base import AlliesSplitCard
from dominion.cards.allies.wizards import WIZARDS_PILE_ORDER, WizardsSplitCard
from dominion.cards.dark_ages.knights import KNIGHT_NAMES
from dominion.cards.dark_ages.ruins import RUIN_VARIANT_NAMES
from dominion.cards.empires.castles import CASTLE_ORDER
from dominion.cards.registry import get_card
from dominion.cards.split_pile import SplitPileMixin
from dominion.reporting.board_pages import (
    RenderedBoard,
    collect_rendered_boards,
    render_board_index,
    render_board_page,
)
from dominion.reporting.card_rankings import catalog_report, simulation_report
from dominion.reporting.optimal_coverage import render_coverage
from dominion.reporting.strategy_links import PageLink
from dominion.reporting.strategy_pages import (
    CURATED_STRATEGY_GUIDES,
    RenderedStrategy,
    _page_shell,
    collect_rendered_strategies,
    render_strategy_index,
    render_strategy_leaderboard,
    render_strategy_page,
    write_curated_strategy_guides,
)
from dominion.simulation.strategy_battle import canonical_landmark_name, canonical_way_name
from dominion.strategy.strategy_loader import StrategyLoader
from dominion.reporting.tournament_state import read_snapshot, tournament_fingerprint, tournament_notice


def _relative_href(target: Path, source: Path) -> str:
    return Path(os.path.relpath(target, source.parent)).as_posix()


def _canonical_card_name(name: str) -> str:
    """Resolve a registered card alias while preserving unknown references."""

    try:
        return get_card(name).name
    except ValueError:
        return name


def _available_board_cards(board: RenderedBoard) -> set[str]:
    """Expand literal board entries with deterministic setup-created cards."""

    available = set(board.config.kingdom_cards)
    pending = list(available)
    while pending:
        name = pending.pop()
        card = get_card(name)
        additions = {card.name, *card.get_additional_piles()}
        additions.update(card.get_additional_non_supply_piles())
        additions.update(getattr(card, "nocturne_piles", {}))
        additions.update(getattr(card, "nocturne_trash_piles", {}))
        if card.heirloom:
            additions.add(card.heirloom)
        if getattr(card, "uses_boons", False):
            additions.add("Will-o'-Wisp")

        if isinstance(card, SplitPileMixin):
            additions.add(card.partner_card_name)
        if isinstance(card, WizardsSplitCard):
            additions.update(WIZARDS_PILE_ORDER)
        if isinstance(card, AlliesSplitCard):
            additions.update(card.pile_order)

        new_names = additions - available
        available.update(new_names)
        pending.extend(new_names)

    if available.intersection(CASTLE_ORDER):
        available.update(CASTLE_ORDER)
    if "Ruins" in available:
        available.update(RUIN_VARIANT_NAMES)
    if "Knights" in available:
        available.update(KNIGHT_NAMES)
    if "Black Market" in available or any(
        get_card(name).cost.potions for name in board.config.kingdom_cards
    ):
        available.add("Potion")

    return available


def strategy_is_compatible(strategy: RenderedStrategy, board: RenderedBoard) -> bool:
    """Return whether all of a strategy's board references exist on a board."""

    available = {
        "Kingdom Cards": _available_board_cards(board),
        "Events": set(board.config.events),
        "Projects": set(board.config.projects),
        "Ways": {canonical_way_name(name) for name in board.config.ways},
        "Landmarks": {
            canonical_landmark_name(name) for name in board.config.landmarks
        },
        "Allies": set(board.config.allies),
    }
    references = {
        **strategy.references,
        "Kingdom Cards": [
            _canonical_card_name(name) for name in strategy.references["Kingdom Cards"]
        ],
        "Ways": [canonical_way_name(name) for name in strategy.references["Ways"]],
        "Landmarks": [
            canonical_landmark_name(name) for name in strategy.references["Landmarks"]
        ],
    }
    return all(set(references[label]).issubset(values) for label, values in available.items())


def _link_catalog(
    strategies: list[RenderedStrategy],
    boards: list[RenderedBoard],
) -> tuple[list[RenderedStrategy], list[RenderedBoard]]:
    linked_strategies = []
    for strategy in strategies:
        source = Path("strategies") / f"{strategy.slug}.html"
        links = tuple(
            PageLink(
                board.display_name,
                _relative_href(Path("boards") / board.page_path, source),
            )
            for board in boards
            if strategy_is_compatible(strategy, board)
        )
        linked_strategies.append(replace(strategy, compatible_boards=links))

    linked_boards = []
    for board in boards:
        source = Path("boards") / board.page_path
        links = tuple(
            PageLink(
                strategy.display_name,
                _relative_href(Path("strategies") / f"{strategy.slug}.html", source),
            )
            for strategy in strategies
            if strategy_is_compatible(strategy, board)
        )
        linked_boards.append(replace(board, compatible_strategies=links))

    return linked_strategies, linked_boards


def render_catalog_home(
    *,
    strategy_count: int,
    board_count: int,
    guide_count: int,
    card_count: int = 0,
    strategy_index_href: str = "strategies/index.html",
    board_index_href: str = "boards/index.html",
    leaderboard_href: str = "strategies/leaderboard.html",
) -> str:
    """Render the landing page that ties the catalog's sections together."""

    def plural(count: int, singular: str, plural_form: str | None = None) -> str:
        return singular if count == 1 else (plural_form or f"{singular}s")

    sections = [
        (
            strategy_index_href,
            "Strategy catalog",
            "Every registered strategy with its defining cards, decision rules, and compatible boards, "
            "alongside the curated strategy guides.",
            f"{strategy_count} {plural(strategy_count, 'strategy', 'strategies')} · "
            f"{guide_count} curated {plural(guide_count, 'guide')}",
        ),
        (
            board_index_href,
            "Board library",
            "Searchable Kingdoms with their cards, landscapes, and the strategies that can play them.",
            f"{board_count} {plural(board_count, 'board')}",
        ),
        (
            leaderboard_href,
            "Leaderboard",
            "Standings from the latest cross-strategy tournament, or a prompt to run one.",
            "compare_all_strategies.py",
        ),
        (
            "strategies/card-rankings.html",
            "Kingdom card rankings",
            "Compare recommendations in written guides with other cards at the same price.",
            "Cost-adjusted selection rates",
        ),
        (
            "strategies/optimal-strategy-coverage.html",
            "Optimal strategy coverage",
            "Find a board where buying each Kingdom card makes a measurable difference.",
            "Purchase evidence by card",
        ),
    ]
    card_nav = ""
    if card_count:
        sections.insert(-1, ("strategies/simulation-rankings.html", "Simulation rankings",
                             "Compare purchase priorities across randomly sampled kingdoms.",
                             "Cost-adjusted selection rates"))
        card_nav = '<a href="cards/index.html">Cards</a>'
        sections.insert(1, ("cards/index.html", "Cards",
                           "Browse costs, types, strategy guides and experimental results by Kingdom card.",
                           f"{card_count} Kingdom cards"))
    cards = "".join(
        '<article class="strategy-card">'
        f'<h2><a href="{escape(href)}">{escape(title)}</a></h2>'
        f"<p>{escape(description)}</p>"
        f'<div class="card-footer"><span>{escape(footer)}</span></div>'
        "</article>"
        for href, title, description, footer in sections
    )
    body = f"""
<main>
<header class="hero">
  <div style="display:flex;align-items:center;gap:18px;flex-wrap:wrap">
    <img src="../assets/crowned-owl.svg" alt="" width="88" height="88">
    <div>
      <p class="eyebrow" style="margin-top:0">Dominion simulator</p>
      <h1>py-overlord</h1>
    </div>
  </div>
  <p class="hero-description">Static reports from the Dominion strategy simulator: the strategy catalog, the board library, tournament standings, and optimal strategy coverage.</p>
  <div class="hero-links">
    <strong>Jump to</strong>
    <a href="{escape(strategy_index_href)}">Strategies</a>
    {card_nav}
    <a href="{escape(board_index_href)}">Boards</a>
    <a href="{escape(leaderboard_href)}">Leaderboard</a>
  </div>
</header>
<div class="catalog-grid">{cards}</div>
</main>
"""
    return _page_shell("py-overlord Reports", body)


def render_catalog_pages(
    output_dir: Path = Path("reports"),
    *,
    boards_root: Path = Path("boards"),
    board_paths: Iterable[Path] | None = None,
    strategy_names: Iterable[str] | None = None,
    loader: StrategyLoader | None = None,
) -> list[Path]:
    """Write reciprocal board and strategy pages and return created paths."""

    from dominion.reporting.strategy_pages import write_archived_strategy_pages

    loader = loader or StrategyLoader()
    snapshot = read_snapshot(output_dir / "strategies" / "leaderboard.html")
    results = snapshot["results"] if snapshot else {}
    context_label = snapshot["context_label"] if snapshot else "a cross-board round robin"
    notice = tournament_notice(snapshot, tournament_fingerprint())
    strategies = collect_rendered_strategies(loader, names=strategy_names)
    boards = collect_rendered_boards(boards_root, paths=board_paths)
    strategies, boards = _link_catalog(strategies, boards)
    written: list[Path] = []
    full = board_paths is None and strategy_names is None
    card_count = 0
    if full:
        from dominion.reporting.optimal_coverage import kingdom_cards
        from dominion.reporting.card_pages import SNAPSHOT, render_cards
        card_count = len(kingdom_cards())
        written.extend(render_cards(output_dir / "cards", boards))

    strategy_dir = output_dir / "strategies"
    board_dir = output_dir / "boards"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    board_dir.mkdir(parents=True, exist_ok=True)
    written.extend(write_curated_strategy_guides(strategy_dir))

    strategy_index = strategy_dir / "index.html"
    strategy_index.write_text(
        render_strategy_index(
            strategies,
            curated_guides=CURATED_STRATEGY_GUIDES,
            coverage_href="optimal-strategy-coverage.html",
            cards_href="../cards/index.html" if full else None,
            board_index_href="../boards/index.html",
            leaderboard_href="leaderboard.html",
            home_href="../index.html",
            archive_href="archived-strategies.html" if strategy_names is None and loader.list_retired_strategies() else None,
        ),
        encoding="utf-8",
    )
    written.append(strategy_index)
    if strategy_names is None:
        written.extend(write_archived_strategy_pages(strategy_dir, loader))
    for strategy in strategies:
        path = strategy_dir / f"{strategy.slug}.html"
        path.write_text(
            render_strategy_page(
                strategy,
                leaderboard_href="leaderboard.html",
            ),
            encoding="utf-8",
        )
        written.append(path)

    coverage = strategy_dir / "optimal-strategy-coverage.html"
    available = {board.page_path.with_suffix("").as_posix(): _available_board_cards(board) for board in boards}
    coverage.write_text(render_coverage(
        boards, available, {item.slug for item in strategies}, card_links=full,
    ), encoding="utf-8")
    written.append(coverage)
    ranking = strategy_dir / "card-rankings.html"
    ranking.write_text(catalog_report(available, card_links=full), encoding="utf-8")
    written.append(ranking)
    if full:
        simulation = strategy_dir / "simulation-rankings.html"
        simulation.write_text(simulation_report(json.loads(SNAPSHOT.read_text())), encoding="utf-8")
        written.append(simulation)

    leaderboard = strategy_dir / "leaderboard.html"
    leaderboard.write_text(
        render_strategy_leaderboard(
            results,
            index_href="index.html",
            board_index_href="../boards/index.html",
            context_label=context_label,
            saved_tournament=snapshot,
            results_notice=notice,
            loader=loader,
        ),
        encoding="utf-8",
    )
    written.append(leaderboard)

    board_index = board_dir / "index.html"
    board_index.write_text(
        render_board_index(
            boards,
            strategy_index_href="../strategies/index.html",
            home_href="../index.html",
        ),
        encoding="utf-8",
    )
    written.append(board_index)
    for board in boards:
        path = board_dir / board.page_path
        path.parent.mkdir(parents=True, exist_ok=True)
        index_href = _relative_href(board_index.relative_to(output_dir), path.relative_to(output_dir))
        path.write_text(render_board_page(board, index_href=index_href), encoding="utf-8")
        written.append(path)

    home = output_dir / "index.html"
    home.write_text(
        render_catalog_home(
            strategy_count=len(strategies),
            board_count=len(boards),
            guide_count=len(CURATED_STRATEGY_GUIDES),
            card_count=card_count,
        ),
        encoding="utf-8",
    )
    written.append(home)

    # These directories are the published catalog. Remove pages for deleted or
    # renamed strategies, boards, and guides so clean and in-place builds agree.
    expected = set(written)
    for directory in [strategy_dir, board_dir] + ([output_dir / "cards"] if full else []):
        for path in directory.rglob("*.html"):
            if path not in expected:
                path.unlink()

    return written
