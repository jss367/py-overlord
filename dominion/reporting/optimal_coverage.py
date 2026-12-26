"""Track deliberate Kingdom purchases supported by published board experiments."""

from dataclasses import dataclass
from html import escape

from dominion.cards.base_card import CardType
from dominion.cards.registry import get_all_card_names, get_card
from dominion.reporting.board_pages import RenderedBoard
from dominion.reporting.card_usage import (
    REPORT_BASIC_CARDS,
    _card_expansion,
    _SECOND_EDITION_REMOVED_CARDS,
)
from dominion.reporting.strategy_pages import (
    _card_chip,
    _page_shell,
    auxiliary_pile_names,
    non_supply_pile_names,
)


@dataclass(frozen=True)
class Study:
    board: str
    guide: str
    strategy: str | None
    purchases: tuple[str, ...]


STUDIES = (
    Study(
        "baron-crossroads",
        "baron-crossroads-guide.html",
        "baron-and-crossroads",
        ("Baron", "Crossroads", "Laboratory"),
    ),
    Study(
        "riverboat-panic",
        "soothsayer-ronin-panic.html",
        "soothsayer-ronin-double-plaza",
        ("River Shrine", "Soothsayer", "Ronin", "Stonemason", "Plaza", "Butcher"),
    ),
    Study(
        "displace-animal-fair",
        "displace-gold-or-wayfarer.html",
        None,
        ("Bounty Hunter", "Supplies", "Wayfarer", "Displace", "Camel Train"),
    ),
    Study(
        "hunting-grounds-ghost-ship",
        "hunting-grounds-ghost-ship-strategy-guide.html",
        "hunting-grounds-ghost-ship",
        ("Raze", "Ghost Ship", "Hunting Grounds", "Farming Village"),
    ),
    Study(
        "jerusalem",
        "jerusalem-strategy-guide.html#ablations",
        "jerusalem-scrying-pool-goons",
        (
            "Ambassador",
            "Fortress",
            "Goons",
            "Scrying Pool",
            "Old Witch",
            "Sea Hag",
            "Bridge Troll",
        ),
    ),
    Study(
        "calibration/first-game",
        "first-game-strategy-guide.html",
        "first-game-militia-market",
        ("Market", "Militia"),
    ),
    Study(
        "shepherd-tragic-hero",
        "cobbler-shepherd-strategy-comparison.html",
        "cobbler-shepherd-growth",
        ("Cobbler", "Shepherd", "Tragic Hero"),
    ),
    Study(
        "stables-ninja-museum",
        "ninja-watchtower-figurine-strategy-guide.html",
        "ninja-watchtower-figurine-money",
        ("Ninja", "Watchtower", "Silk Merchant", "Figurine", "Pendant"),
    ),
)

# Follow the guide's interpretation of each comparison, including inconclusive results.
# Key by board as well as card so a finding never transfers to another kingdom.
REMOVALS = {
    ("baron-crossroads", "Baron"): ("70.5%", 1000, True),
    ("baron-crossroads", "Crossroads"): ("56.5%", 1000, True),
    ("jerusalem", "Scrying Pool"): ("98.7%", 300, True),
    ("jerusalem", "Fortress"): ("95.0%", 300, True),
    ("jerusalem", "Ambassador"): ("90.7%", 300, True),
    ("jerusalem", "Goons"): ("71.0%", 300, True),
    ("jerusalem", "Bridge Troll"): ("57.0%", 300, False),
    ("jerusalem", "Old Witch"): ("52.5%", 300, False),
    ("jerusalem", "Sea Hag"): ("50.2%", 300, False),
}


# The guides have since revised these strategies. Keep these results out of the total.
EARLIER_TESTS = {
    ("riverboat-panic", "Ronin"): "60.90% in 1,000 games",
    ("riverboat-panic", "Butcher"): "62.55% in 1,000 games",
    ("displace-animal-fair", "Displace"): "56.2% in 2,400 games",
    ("displace-animal-fair", "Camel Train"): "51.4% in 2,400 games",
}


def kingdom_cards() -> set[str]:
    """Count individual purchasable cards, including the members of mixed piles."""
    excluded = (
        REPORT_BASIC_CARDS
        | non_supply_pile_names()
        | auxiliary_pile_names()
        | {"Knights"}
    )
    return {
        card.name
        for card in map(get_card, get_all_card_names())
        if card.name not in excluded
        and not card.is_heirloom
        and CardType.LOOT not in card.types
    }


def render_coverage(
    boards: list[RenderedBoard],
    available: dict[str, set[str]],
    strategy_slugs: set[str],
) -> str:
    cards = kingdom_cards()
    by_path = {board.page_path.with_suffix("").as_posix(): board for board in boards}
    rows = []
    counts = dict.fromkeys(("Covered", "Candidate", "Open"), 0)
    expansions = set()
    for name in sorted(cards, key=str.casefold):
        expansion = _card_expansion(name)
        expansions.add(expansion)
        evidence = []
        covered = False
        for study in STUDIES:
            if name not in study.purchases or name not in available.get(
                study.board, set()
            ):
                continue
            result = REMOVALS.get((study.board, name))
            detail = "Recommended purchase"
            if result:
                rate, games, decisive = result
                covered |= decisive
                detail = f"<strong>{rate}</strong> vs. omission · {games:,} games"
                if not decisive:
                    detail += " · Inconclusive"
            elif earlier := EARLIER_TESTS.get((study.board, name)):
                detail = (
                    f"Earlier version vs. omission · {earlier}. Retest revised plan."
                )
            links = f'<a href="{escape(study.guide)}">Guide</a>'
            if study.strategy and study.strategy in strategy_slugs:
                links += f' · <a href="{escape(study.strategy)}.html">Strategy</a>'
            evidence.append(
                f"<div>{board_link(by_path[study.board])} · {links}<br>{detail}</div>"
            )
        status = "Covered" if covered else "Candidate" if evidence else "Open"
        options = [
            board_link(board)
            for path, board in by_path.items()
            if name in available[path]
        ]
        if not options:
            choices = "No board yet"
        elif len(options) == 1:
            choices = options[0]
        else:
            choices = f"<details><summary>{len(options)} boards</summary>{'<br>'.join(options)}</details>"
        counts[status] += 1
        retired = name in _SECOND_EDITION_REMOVED_CARDS
        rows.append(
            (
                list(counts).index(status),
                f"""
<tr data-status="{status}" data-set="{escape(expansion)}" data-retired="{int(retired)}" data-boards="{len(options)}">
<td>{_card_chip(name)}<small>{escape(expansion)}{" · First edition only" if retired else ""}</small></td>
<td><span class="badge">{status}</span></td>
<td>{"".join(evidence) or "No purchase study logged"}</td><td>{choices}</td></tr>""",
            )
        )
    total = len(cards)
    done = counts["Covered"]
    sets = "".join(f"<option>{escape(s)}</option>" for s in sorted(expansions))
    body = f"""
<nav><a href="../index.html">Reports</a><a href="index.html">Strategies</a>
<a href="card-strategy-usage.html">Card strategy usage</a><a href="../boards/index.html">Boards</a></nav>
<header class="hero">
<p class="eyebrow">Kingdom card research</p>
<h1>Optimal Strategy Coverage</h1>
<p class="hero-description">Find a board for every Kingdom card where buying it improves the best strategy we know.</p>
<h2>{done} of {total} covered · {done / total:.1%}</h2>
<progress value="{done}" max="{total}" aria-label="Overall coverage"></progress>
<p>{counts["Candidate"]} candidates · {counts["Open"]} open</p>
</header>
<section class="section">
<p><strong>Covered</strong> means a published strategy deliberately buys the card and clearly beat a version
that skipped it on the same board. Rates show how the original performed. A stronger alternative may still exist.</p>
<p><strong>Candidate</strong> means a guide recommends buying it but the tracker lacks a decisive removal test.
<strong>Open</strong> means no recommendation has been logged here. Evidence is curated from {len(STUDIES)} guides across the full catalog.
Tests of earlier versions stay pending until the revised plan is tested.</p>
<details><summary>Which cards count?</summary>
<p>Each registered Kingdom card counts once, including first editions and individual cards in shared piles.
Basic and starting cards, auxiliary piles, Loot and other non-supply cards are excluded.
Free gains and strategy references alone do not qualify. Board links show where to test a card.</p></details>
<form>
<input class="search" type="search" aria-label="Search cards or boards" placeholder="Find a card or board">
<select class="search" aria-label="Expansion"><option value="">All expansions</option>{sets}</select>
<select class="search" aria-label="Progress"><option value="">All statuses</option>
<option>Covered</option><option>Candidate</option><option>Open</option><option>Uncovered</option></select>
<label><input type="checkbox"> Hide retired cards</label>
<label><input type="checkbox"> Only cards without a board</label>
<button type="reset">Reset</button>
</form>
<p role="status">Showing {total} cards</p>
<div class="results"><table aria-label="Kingdom purchase evidence">
<thead><tr><th>Card</th><th>Status</th><th>Purchase evidence</th><th>Available boards</th></tr></thead>
<tbody>{"".join(row for _, row in sorted(rows, key=lambda pair: pair[0]))}</tbody>
</table></div></section>{_SCRIPT}"""
    return _page_shell("Optimal Strategy Coverage", body, extra_styles=_STYLES)


def board_link(board: RenderedBoard) -> str:
    return f'<a href="../boards/{escape(board.page_path.as_posix())}">{escape(board.display_name)}</a>'


_STYLES = """
progress {width:100%; accent-color:#246854}
form {display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:24px 0 12px}
form .search {width:auto; max-width:100%; margin:0}
form button, summary {cursor:pointer; color:var(--accent-dark); font-weight:700}
form button {background:none; border:none; font:inherit; text-decoration:underline}
.results {overflow:auto; max-height:75vh}
.results table {overflow:visible; min-width:740px; font-size:.91rem}
.results th {z-index:1}
.results td:first-child {width:24%}
.results td:last-child {width:24%}
small {display:block; color:var(--muted); margin-top:5px}
.badge {display:inline-block; border-radius:20px; background:#eeeae0; padding:4px 10px; font-weight:700}
[data-status=Covered] .badge {background:#d8efde; color:#185437}
[data-status=Candidate] .badge {background:#ffedbe; color:#744806}
"""

_SCRIPT = """
<script>
const form = document.querySelector('form');
const [query, expansion, progress, current, missing] = form.elements;
const rows = Array.from(document.querySelectorAll('tbody tr'), row => [row, row.textContent.toLowerCase()]);
function filter() {
  const term = query.value.trim().toLowerCase();
  let visible = 0, covered = 0;
  for (const [row, text] of rows) {
    const data = row.dataset;
    const matches = progress.value === 'Uncovered' ? data.status !== 'Covered'
      : !progress.value || data.status === progress.value;
    row.hidden = !matches || !text.includes(term) || (expansion.value && expansion.value !== data.set)
      || (current.checked && data.retired === '1') || (missing.checked && data.boards !== '0');
    if (!row.hidden) {
      visible++;
      if (data.status === 'Covered') covered++;
    }
  }
  document.querySelector('[role=status]').textContent = visible
    ? `Showing ${visible} · ${covered} covered · ${visible - covered} remaining` : 'No cards match these filters.';
  document.querySelector('.results').scrollTop = 0;
}
form.oninput = filter;
form.onreset = () => requestAnimationFrame(filter);
form.onsubmit = event => event.preventDefault();
filter();
</script>
"""
