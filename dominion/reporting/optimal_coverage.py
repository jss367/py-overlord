"""Track deliberate Kingdom purchases supported by published board experiments."""

from dataclasses import dataclass
from html import escape
from math import log, sqrt

from dominion.cards.base_card import CardType
from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.cards.registry import get_all_card_names, get_card
from dominion.reporting.board_pages import RenderedBoard
from dominion.reporting.card_metadata import (
    REPORT_BASIC_CARDS,
    _card_expansion,
)
from dominion.reporting.strategy_links import card_filename
from dominion.reporting.strategy_pages import (
    CURATED_STRATEGY_GUIDES,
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
    earlier_guide: str | None = None
    context: str = ""


STUDIES = (
    Study(
        "baron-crossroads",
        "baron-crossroads-guide.html",
        "baron-and-crossroads",
        ("Baron", "Crossroads", "Laboratory"),
    ),
    Study(
        "poor-house-shelters",
        "poor-house-shelters-strategy-guide.html",
        "poor-house-and-squire-engine",
        ("Forager", "Squire", "Poor House", "Hunting Grounds"),
        context="Both players start with Shelters.",
    ),
    Study(
        "albuquerque",
        "albuquerque-strategy-guide.html",
        "albuquerque-best-found",
        ("Masquerade", "King's Court", "Wharf", "Wandering Minstrel", "Bridge"),
    ),
    Study(
        "bilbao",
        "bilbao-strategy-guide.html",
        "bilbao-best-found",
        ("Anvil", "Feodum", "Fool's Gold"),
    ),
    Study(
        "hyderabad",
        "hyderabad-strategy-guide.html",
        "hyderabad-best-found",
        ("Scholar", "Stockpile", "Ducat"),
    ),
    Study(
        "kolkata",
        "kolkata-strategy-guide.html",
        "kolkata-best-found",
        ("Bandit Camp", "Stables", "Bard"),
    ),
    Study(
        "lisbon",
        "lisbon-strategy-guide.html",
        "lisbon-best-found",
        ("City", "Clerk", "Gardens", "Peddler"),
    ),
    Study(
        "port-moresby",
        "port-moresby-strategy-guide.html",
        "port-moresby-best-found",
        ("Messenger", "Trail", "Quartermaster", "Barbarian"),
    ),
    Study(
        "old-witch-rabble",
        "old-witch-rabble-strategy-guide.html",
        "old-witch-rabble-best-found",
        ("Warehouse", "Soothsayer", "Caravan", "Spices"),
    ),
    Study(
        "collection-imperial-envoy",
        "collection-swindler-strategy-guide.html",
        "collection-swindler-rush",
        ("Swindler", "Collection", "Village", "Fishmonger", "Sleigh", "Tent"),
    ),
    Study(
        "cursed-band-biding-time",
        "cursed-band-biding-time-strategy-guide.html",
        None,
        ("Band of Misfits", "Poet", "Experiment", "King's Cache", "Altar"),
    ),
    Study(
        "groundskeeper-margrave",
        "groundskeeper-margrave-strategy-guide.html",
        "margrave-library-monument-engine",
        (
            "Margrave",
            "Library",
            "Monument",
            "Border Village",
            "Fishing Village",
            "Junk Dealer",
        ),
    ),
    Study(
        "kimberley",
        "kimberley-mine-engine-strategy-guide.html",
        "kimberley-mine-engine",
        ("Mine", "Laboratory", "Mining Village", "Priest", "Market Square"),
    ),
    Study(
        "random-unused-card-kingdom",
        "random-unused-card-kingdom-guide.html",
        "random-kingdom-shepherd-embassy-money",
        ("Bauble", "Shepherd", "Embassy"),
    ),
    Study(
        "recruiter-kitsune",
        "recruiter-kitsune-strategy-guide.html",
        "recruiter-kitsune-courtyard-engine",
        ("Recruiter", "Kitsune", "Inventor", "Treasurer", "Villa", "Courtyard"),
    ),
    Study(
        "tea-house-kind-emperor",
        "tea-house-kind-emperor-strategy-guide.html",
        "tea-house-kind-emperor",
        ("Tea House", "Imperial Envoy", "Fortune Hunter"),
    ),
    Study(
        "butcher-sentry",
        "sentry-artisan-strategy-guide.html",
        "sentry-artisan-butcher",
        ("Artisan", "Sentry", "Laboratory", "Throne Room", "Candlestick Maker"),
    ),
    Study(
        "torture-campaign",
        "strategy-retirement-review.html",
        "torture-campaign-v25",
        ("Torturer", "Inn", "Taskmaster", "Patrol", "Patrician"),
        context="The retirement review retained this benchmark.",
    ),
    Study(
        "suzhou",
        "challenger-search-results.html",
        "suzhou-great-hall-engine",
        (
            "Groundskeeper",
            "Ironworks",
            "Laboratory",
            "Market",
            "Bridge",
            "Village",
            "Crossroads",
            "Great Hall",
            "Mill",
        ),
        earlier_guide="suzhou-groundskeeper-strategy-guide.html",
    ),
    Study(
        "calibration/chapel-witch",
        "challenger-search-results.html",
        "double-witch-early-estates",
        ("Witch",),
    ),
    Study(
        "minion-courtier",
        "challenger-search-results.html",
        "double-courtier-money",
        ("Courtier",),
    ),
    Study(
        "stables-highway",
        "challenger-search-results.html",
        "gold-before-margrave",
        ("Margrave",),
    ),
    Study(
        "calibration/wharf-big-money",
        "challenger-search-results.html",
        "big-money-wharf",
        ("Wharf",),
    ),
    Study(
        "calibration/smithy-big-money",
        "challenger-search-results.html",
        "double-smithy",
        ("Smithy",),
    ),
    Study(
        "calibration/gardens-workshop",
        "challenger-search-results.html",
        "workshop-first-gardens",
        ("Workshop", "Gardens"),
    ),
    Study(
        "oslo",
        "engine-generation.html",
        None,
        (
            "Anvil",
            "Bank",
            "King's Court",
            "Grand Market",
            "Magnate",
            "Workers' Village",
        ),
        context="The newer engine scored 76.9% against the published Oslo strategy.",
    ),
    Study(
        "sentry-hunting-party",
        "adaptive-refinement.html",
        None,
        ("Sentry", "Hunting Party", "Bazaar", "Vassal", "Candlestick Maker"),
        context="The selected deck scored 61.6% against the specialist.",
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


@dataclass(frozen=True)
class RemovalTest:
    """Fixed sample of independent seeds, each played once per seat."""

    pairs: int
    wins: int
    ties: int
    comparisons: int

    def __post_init__(self):
        if self.pairs < 1 or self.comparisons < 1:
            raise ValueError("Expected positive seed and comparison counts")
        if min(self.wins, self.ties) < 0 or self.wins + self.ties > self.games:
            raise ValueError("Invalid game outcomes")

    @property
    def games(self) -> int:
        return 2 * self.pairs

    @property
    def score(self) -> float:
        return (self.wins + self.ties / 2) / self.games

    @property
    def lower_bound(self) -> float:
        # Pair means are bounded in [0, 1]. Bonferroni needs no independence
        # between the different comparisons made in the same study.
        margin = sqrt(log(self.comparisons / 0.05) / (2 * self.pairs))
        return max(0.0, self.score - margin)

    @property
    def qualifies(self) -> bool:
        return self.lower_bound > 0.5


# scripts/data/jerusalem_ablation_summary.json includes two additional
# comparisons beyond the seven single-card omissions.
REMOVALS = {
    # Four blind comparisons and three omissions on separate fresh seed ranges.
    ("baron-crossroads", "Baron"): RemovalTest(1000, 1380, 0, 7),
    ("baron-crossroads", "Crossroads"): RemovalTest(1000, 1161, 0, 7),
    ("baron-crossroads", "Laboratory"): RemovalTest(1000, 1238, 0, 7),
    # scripts/data/poor_house_shelters_validation.json, counting all of its comparisons.
    ("poor-house-shelters", "Forager"): RemovalTest(500, 792, 0, 27),
    ("poor-house-shelters", "Squire"): RemovalTest(500, 980, 0, 27),
    ("poor-house-shelters", "Poor House"): RemovalTest(500, 990, 5, 27),
    ("poor-house-shelters", "Hunting Grounds"): RemovalTest(500, 616, 0, 27),
    ("groundskeeper-margrave", "Monument"): RemovalTest(150, 214, 0, 7),
    ("kimberley", "Mine"): RemovalTest(500, 905, 0, 28),
    ("kimberley", "Priest"): RemovalTest(500, 759, 0, 28),
    ("kimberley", "Market Square"): RemovalTest(500, 518, 0, 28),
    ("recruiter-kitsune", "Inventor"): RemovalTest(300, 328, 0, 12),
    ("recruiter-kitsune", "Kitsune"): RemovalTest(300, 554, 0, 12),
    ("collection-imperial-envoy", "Collection"): RemovalTest(500, 978, 0, 16),
    ("jerusalem", "Scrying Pool"): RemovalTest(150, 296, 0, 9),
    ("jerusalem", "Fortress"): RemovalTest(150, 285, 0, 9),
    ("jerusalem", "Ambassador"): RemovalTest(150, 272, 0, 9),
    ("jerusalem", "Goons"): RemovalTest(150, 213, 0, 9),
    ("jerusalem", "Bridge Troll"): RemovalTest(150, 170, 2, 9),
    ("jerusalem", "Old Witch"): RemovalTest(150, 157, 1, 9),
    ("jerusalem", "Sea Hag"): RemovalTest(150, 149, 3, 9),
}


# The guides have since revised these strategies. Keep these results out of the total.
EARLIER_TESTS = {
    ("suzhou", "Groundskeeper"): "96.0% in 400 games",
    ("suzhou", "Ironworks"): "83.8% in 400 games",
    ("suzhou", "Great Hall"): "80.9% in 400 games",
    ("suzhou", "Crossroads"): "69.6% in 400 games",
    ("suzhou", "Mill"): "66.2% in 400 games",
    ("suzhou", "Bridge"): "58.8% in 400 games",
    ("suzhou", "Laboratory"): "51.2% in 400 games",
    ("riverboat-panic", "Ronin"): "60.90% in 1,000 games",
    ("riverboat-panic", "Butcher"): "62.55% in 1,000 games",
    ("displace-animal-fair", "Displace"): "56.2% in 2,400 games",
    ("displace-animal-fair", "Camel Train"): "51.4% in 2,400 games",
}


NOTES = {
    (
        "poor-house-shelters",
        "Poor House",
    ): "Without it the engine has almost no coins. Against a copy that buys Gold and Silver instead it scored 73.7% in 1,000 games.",
    ("kimberley", "Mine"): "The opponent opened Laboratory instead.",
    ("kimberley", "Priest"): "The opponent took Silver second.",
    ("recruiter-kitsune", "Kitsune"): "The opponent took Recruiter first.",
    (
        "collection-imperial-envoy",
        "Swindler",
    ): "The rush scored 81.0% in 1,000 games against a Silver opening that still allowed Swindler buys for tokens.",
    (
        "collection-imperial-envoy",
        "Collection",
    ): "The opponent also dropped the token-buying rule and changed its first $5 preference.",
    (
        "kolkata",
        "Bandit Camp",
    ): "The guide reports a 4–8 point advantage without a final paired rate.",
    (
        "kolkata",
        "Bard",
    ): "The guide reports a 10–15 point loss when omitted, without a final paired rate.",
    (
        "calibration/gardens-workshop",
        "Gardens",
    ): "Buy after Workshops run out. The counterstrategy prioritizes free Gardens.",
    (
        "suzhou",
        "Great Hall",
    ): "Ironworks can gain it for free. Spare buys also target it for points.",
    (
        "suzhou",
        "Mill",
    ): "Ironworks can gain it for free. Spare buys also target it for points.",
}


OTHER_GUIDES = {
    "This custom kingdom has no separate board page": ("patrol-and-mill.html",),
    "Later searches found a stronger plan on the same board": (
        "butcher-sentry-smithy-comparison.html",
        "minion-courtier-strategy-guide.html",
        "oslo-strategy-guide.html",
        "sentry-hunting-party-strategy-guide.html",
        "shepherd-tragic-hero-strategy-guide.html",
        "stables-highway-strategy-guide.html",
        "suzhou-groundskeeper-strategy-guide.html",
    ),
    "These follow-ups support the listed purchases or change how to play and gain cards": (
        "bilbao-shaman-feodum-mill-strategy-guide.html",
        "discovering-draw-engines.html",
        "mine-guildhall-strategy-guide.html",
        "multiple-provinces-with-butcher.html",
    ),
    "Both Lucky Coin studies need another run after the Mining Road income correction": (
        "lucky-coin-lookahead-audit.html",
        "lucky-coin-ruins-strategy-guide.html",
    ),
    "These Oslo experiments used earlier simulation and scoring rules": (
        "oslo-reflective-proposals-and-final-recommendations.html",
        "oslo-reflective-shared-budget-benchmark.html",
        "oslo-reflective-strategy-search-pilot.html",
        "oslo-strategic-genome-coverage.html",
    ),
    "These studies test decisions, rules or search methods without selecting an additional purchase plan": (
        "barge-sleigh-and-torturer-policy-evaluation.html",
        "blind-strategy-search.html",
        "refinement-benchmark.html",
        "capitalism-and-inheritance-rules-and-policy-compatibility.html",
        "card-reactions-investment-and-exile-evaluation.html",
        "city-quarter-and-chapel.html",
        "free-gains-and-quartermaster-policy-evaluation.html",
        "gain-effect-ordering-and-searchable-card-policies.html",
        "ironworks-and-engineer-contextual-gain-evaluation.html",
        "remaining-named-card-decisions-and-rules.html",
        "rival-evaluation.html",
        "strategy-search-limits.html",
        "supply-action-selection-evaluation.html",
        "trashing-discard-and-next-turn-card-decisions.html",
    ),
    "The Rebuild comparison uses only three piles. The unused-card ranking proposes no specific kingdom": (
        "strategy-retirement-and-rebuild-comparison.html",
        "ten-strongest-unused-cards.html",
    ),
}


def _review_summary() -> str:
    titles = {guide.filename: guide.display_name for guide in CURATED_STRATEGY_GUIDES}
    sources = {s.guide.split("#")[0] for s in STUDIES}
    reviewed = sources.union(*OTHER_GUIDES.values())
    summary = [
        f"<details><summary>Guide review · {len(reviewed)} of {len(titles)} reviewed</summary>",
        f"<p>{len(sources)} guides supply the purchase recommendations in the table. "
        "The remaining guides are grouped by why they add no separate purchase.</p>",
    ]
    for reason, filenames in OTHER_GUIDES.items():
        links = " · ".join(
            f'<a href="{escape(name)}">{escape(titles[name])}</a>' for name in filenames
        )
        summary.append(f"<p><strong>{escape(reason)}</strong><br>{links}</p>")
    summary.append("</details>")
    return "".join(summary)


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
    *, card_links=False,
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
            detail = escape(study.context) or "Recommended purchase"
            if result:
                covered |= result.qualifies
                detail = (
                    f"<strong>{result.score:.1%}</strong> vs. omission · {result.games:,} games"
                    f"<br>Lower bound {result.lower_bound:.2%} · {result.comparisons} comparisons"
                )
                if not result.qualifies:
                    detail += " · Inconclusive"
            elif earlier := EARLIER_TESTS.get((study.board, name)):
                detail = (
                    f"Earlier version vs. omission · {earlier}. Retest revised plan."
                )
            if note := NOTES.get((study.board, name)):
                detail += f"<small>{escape(note)}</small>"
            links = f'<a href="{escape(study.guide)}">Guide</a>'
            if study.strategy and study.strategy in strategy_slugs:
                links += f' · <a href="{escape(study.strategy)}.html">Strategy</a>'
            if study.earlier_guide and (study.board, name) in EARLIER_TESTS:
                links += f' · <a href="{escape(study.earlier_guide)}">Earlier test</a>'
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
        retired = name in SECOND_EDITION_REMOVED_CARDS
        if not retired:
            counts[status] += 1
        chip = _card_chip(name)
        if card_links:
            chip = f'<a href="../cards/{card_filename(name)}">{chip}</a>'
        rows.append(
            (
                list(counts).index(status),
                f"""
<tr data-status="{status}"{" hidden" if retired else ""} data-set="{escape(expansion)}" data-retired="{int(retired)}" data-boards="{len(options)}">
<td>{chip}<small>{escape(expansion)}{" · First edition only" if retired else ""}</small></td>
<td><span class="badge">{status}</span></td>
<td>{"".join(evidence) or "No purchase study logged"}</td><td>{choices}</td></tr>""",
            )
        )
    total = sum(counts.values())
    done = counts["Covered"]
    sets = "".join(f"<option>{escape(s)}</option>" for s in sorted(expansions))
    body = f"""
<nav><a href="../index.html">Reports</a><a href="card-rankings.html">Card rankings</a><a href="index.html">Strategies</a>
<a href="../boards/index.html">Boards</a></nav>
<header class="hero">
<p class="eyebrow">Kingdom card research</p>
<h1>Optimal Strategy Coverage</h1>
<p class="hero-description">Find a board for every Kingdom card where buying it improves the best strategy we know.</p>
<h2>{done} of {total} current cards covered · {done / total:.1%}</h2>
<progress value="{done}" max="{total}" aria-label="Overall coverage"></progress>
<p>{counts["Candidate"]} candidates · {counts["Open"]} open</p>
</header>
<section class="section">
<p><strong>Covered</strong> means a published strategy deliberately buys the card and its score against
the same plan skipping that card has a lower confidence bound above 50%. Notes flag replacement purchases or other rule changes that may also affect the score. A stronger alternative may still exist.</p>
<details><summary>How does a card qualify?</summary>
<p>Choose the plan and sample size before testing. Play each fresh seed twice, swapping seats.
A win scores 1, a tie ½ and a loss 0. Each pair contributes one independent score.</p>
<p>We use a one-sided 95% Hoeffding bound with a Bonferroni correction for all comparisons in the study.
For <var>n</var> seed pairs and <var>m</var> comparisons, subtract √(ln(<var>m</var> / 0.05) / (2<var>n</var>))
from the average score, with a floor of zero. We compare the unrounded bound to 50%.
The 95% guarantee applies within each study, not across the entire catalog.</p></details>
<p><strong>Candidate</strong> means a guide recommends buying it but the tracker lacks a decisive removal test.
<strong>Open</strong> means no recommendation has been logged here. The tracker links purchase recommendations for {len({study.board for study in STUDIES})} boards.
Tests of earlier versions stay pending until the revised plan is tested.</p>
<details><summary>Which cards count?</summary>
<p>Each registered Kingdom card counts once, including individual cards in shared piles. The overall goal excludes retired cards. You can show them for historical research.
Basic and starting cards, auxiliary piles, Loot and other non-supply cards are excluded.
Free gains and strategy references alone do not qualify. Board links show where to test a card.</p></details>
{_review_summary()}
<form>
<input class="search" type="search" aria-label="Search cards or boards" placeholder="Find a card or board">
<select class="search" aria-label="Expansion"><option value="">All expansions</option>{sets}</select>
<select class="search" aria-label="Progress"><option value="">All statuses</option>
<option>Covered</option><option>Candidate</option><option>Open</option><option>Uncovered</option></select>
<label><input type="checkbox" checked> Hide retired cards</label>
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
td div + div {border-top:1px solid var(--border); margin-top:10px; padding-top:10px}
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
