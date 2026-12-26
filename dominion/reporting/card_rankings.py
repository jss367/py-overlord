"""Compare purchase targets with other cards at the same printed price."""

from collections import Counter, defaultdict
from functools import cache
from html import escape
from math import sqrt

from dominion.cards.registry import get_card
from dominion.reporting.strategy_links import card_filename
from dominion.reporting.card_metadata import _card_expansion
from dominion.reporting.optimal_coverage import STUDIES, REMOVALS, kingdom_cards
from dominion.reporting.strategy_pages import _page_shell


def random_report(results, total, failures=()):
    boards = [
        (str(seed), f"{seed}/index.html", row["cards"], row["targets"])
        for seed, row in sorted(results.items())
    ]
    errors = " · ".join(
        f'<a href="{seed}/error.txt">{seed}</a>' for seed in sorted(failures)
    )
    excluded = (
        f"<details><summary>{len(failures)} failed boards excluded</summary>"
        f"<p>Replacement seeds follow the original sample. Failures may bias the ranking.</p>{errors}</details>"
        if errors
        else ""
    )
    promoted = sum(r["promoted"] for r in results.values())
    games = sum(r["games"] for r in results.values())
    return render(
        boards,
        f"""<p>{len(boards):,} of {total:,} random kingdoms · {games:,} games ·
    {promoted:,} challengers passed validation</p>{excluded}
    <p>Each kingdom gets 1,000 search games and 100 fresh pairs against Big Money with seats reversed.
    We count the final recommendation’s purchase priorities, including conditional targets.
    Failed challenges retain Big Money. A target can go unbought. Free-gain priorities are excluded.</p>
    <p>Ten piles sampled uniformly without replacement per board from the
    <a href="manifest.json">eligible pool</a>. The pool excludes retired cards, mixed piles,
    Potion and Debt costs, Heirlooms, Omens, Liaisons and selected setup-dependent cards.
    Search quality varies by card. Refresh to see saved progress.</p>""",
        random=True,
    )


def catalog_report(available, *, card_links=False):
    kingdom = kingdom_cards()
    boards = [
        (s.board, s.guide, available[s.board] & kingdom, s.purchases)
        for s in STUDIES
        if s.board in available
    ]
    return render(
        boards,
        """<p>Each reviewed board counts once. A selection means the guide recommends buying
    the card. The kingdoms were hand-picked, sometimes to favor a particular card.
    Shared piles count each member, even if it rarely becomes available.
    See <a href="optimal-strategy-coverage.html">coverage</a> for removal tests.</p>""",
        card_links=card_links,
    )


@cache
def price(name):
    cost = get_card(name).cost
    return (cost.coins, cost.potions, cost.debt)


def scores(boards, seen=None):
    if seen is None:
        seen = defaultdict(list)
    hits = Counter()
    for board, href, cards, picks in boards:
        for name in sorted(set(cards)):
            chosen = name in picks
            seen[name].append((board, href, chosen))
            hits[name] += chosen
    counts = {name: (len(entries), hits[name]) for name, entries in seen.items()}
    return score_counts(counts)


def score_counts(counts):
    totals = Counter()
    selected = Counter()
    for name, (n, k) in counts.items():
        totals[price(name)] += n
        selected[price(name)] += k
    for name, (n, k) in counts.items():
        peers = totals[price(name)] - n
        baseline = (selected[price(name)] - k) / peers if peers else None
        # Posterior mean minus prior mean, with five peer-weighted observations.
        lift = (k - n * baseline) / (n + 5) if peers >= 10 else None
        yield name, n, k, baseline, peers, lift


def interval(k, n):
    z = 1.96
    center = k + z * z / 2
    span = z * sqrt(k * (1 - k / n) + z * z / 4)
    return max(0, (center - span) / (n + z * z)), min(1, (center + span) / (n + z * z))


def render(boards, intro, random=False, *, card_links=False):
    evidence = defaultdict(list)
    return _render(scores(boards, evidence), len(boards), intro, random, card_links, evidence)


def simulation_report(snapshot):
    counts = {
        name: (row["Random"], row["Random selected"])
        for name, row in snapshot["cards"].items() if row.get("Random")
    }
    intro = f"""<p>Updated {escape(snapshot["updated"])} · Random kingdoms only.
    Each search tests strategies against Big Money. A selection means the final plan
    targets the purchase, even if it never buys the card. Free gains do not count.</p>
    <p>Each kingdom has ten eligible coin piles. Debt studies, targeted tests and
    failed searches are excluded. Search limitations can favor some cards.
    Follow a card name for its experimental results.</p>"""
    return _render(score_counts(counts), snapshot["totals"]["Random"], intro, True, True, None)


def _render(rows, total, intro, random, card_links, evidence):
    public = evidence is None
    ranked = sorted(rows, key=lambda r: (r[-1] is None, -(r[-1] or 0), -r[1], r[0]))
    rows = []
    prices = set()
    ranks = {}
    for index, (name, n, k, baseline, peers, lift) in enumerate(ranked, 1):
        rank = ranks.setdefault(lift, index) if lift is not None else "—"
        entries = () if public else evidence[name]
        coins, potion, debt = price(name)
        cost = (
            f"${coins}"
            + (" + Potion" if potion else "")
            + (f" + {debt} Debt" if debt else "")
        )
        prices.add((price(name), cost))
        low, high = interval(k, n)
        links = [f'<a href="../cards/{card_filename(name)}">Card details and experiments</a>'] if card_links and not public else []
        for board, href, chosen in entries:
            test = REMOVALS.get((board, name))
            note = "Selected" if chosen else "Skipped"
            if test and not random:
                note += f" · {test.score:.1%} vs omission" + (
                    " ✓" if test.qualifies else " (uncertain)"
                )
            board_label = (
                board if random else board.split("/")[-1].replace("-", " ").title()
            )
            links.append(f'<a href="{escape(href)}">{escape(board_label)}</a> · {note}')
        label = f"{lift * 100:+.1f}" if lift is not None else "—"
        peer = f"{baseline:.1%}" if baseline is not None else "—"
        color = "#196449" if (lift or 0) > 0 else "#863f2e" if lift else "inherit"
        bar = ""
        if lift is not None:
            width = min(50, abs(lift) * 150)
            left = 50 if lift >= 0 else 50 - width
            bar = f'<div class="lift"><i style="left:{left:.1f}%;width:{width:.1f}%"></i></div>'
        card = (
            f'<a href="../cards/{card_filename(name)}">{escape(name)}</a>'
            if public else f'<details><summary>{escape(name)}</summary>{"<br>".join(links)}</details>'
        )
        rows.append(f"""<tr data-cost="{cost}" data-n="{n}">
<td>{rank}</td>
<td>{card}<small>{escape(_card_expansion(name))}</small></td>
<td>{cost}</td><td>{k} / {n}</td><td>{k / n:.1%}<small>{low:.0%}–{high:.0%}</small></td>
<td>{peer}<small>{peers:,} appearances</small></td><td style="color:{color}"><b>{label}</b>{bar}</td></tr>""")
    title = "Random kingdom rankings" if random else "Kingdom card rankings"
    nav = (
        ""
        if random
        else '<nav><a href="../index.html">Reports</a><a href="index.html">Strategies</a></nav>'
    )
    if public:
        title = "Simulation rankings"
        nav = '<nav><a href="../index.html">Reports</a><a href="../cards/index.html">Cards</a><a href="card-rankings.html">Guide rankings</a></nav>'
    elif card_links:
        nav = nav.replace("</nav>", '<a href="simulation-rankings.html">Simulation rankings</a></nav>')
    hint = "" if public else "Expand a name to inspect the boards."
    if not random:
        hint += " A check marks a qualifying removal test."
    options = "".join(f"<option>{c}</option>" for _, c in sorted(prices))
    body = f"""{nav}<header class="hero"><p class="eyebrow">{total:,} boards · {len(rows)} cards observed</p>
<h1>{title}</h1><p class="hero-description">Which cards earn a place more often than others at the same price?</p>
{intro}</header>
<details><summary>How to read the ranking</summary>
<p>Lift is the selection rate minus the rate for all other card appearances at the same printed cost,
in percentage points. We multiply that difference by boards ÷ (boards + 5) to temper small samples.
For example, two selections in two boards against a 30% baseline yield +20 points.
A dash means fewer than ten peer appearances. Cards never offered are omitted.</p>
<p>The ranges are 95% Wilson intervals for raw selection rates. They show sample size uncertainty only.
Board design, card interactions and search limitations can bias results. Lift measures selection frequency. It cannot predict win probability. {hint}</p></details>
<form><input type="search" class="search" placeholder="Find card or expansion" aria-label="Card or expansion">
<select aria-label="Price"><option value="">All prices</option>{options}</select>
<label>Minimum boards <input type="number" min="1" value="1"></label>
<button type="reset">Reset</button></form><p role="status"></p>
<div class="scroll"><table><thead><tr><th>Rank</th><th>Card and evidence</th><th>Price</th>
<th>Selected</th><th>Rate · 95% range</th><th>Peers</th><th>Lift (points)</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<script>
const form=document.querySelector('form'), [query,price,min]=form.elements;
const rows=[...document.querySelectorAll('tbody tr')];
function update(){{
 let count=0;
 for(const row of rows){{
 const name=row.querySelector('td:nth-child(2) :is(summary,a)').textContent+' '+row.querySelector('small').textContent;
 row.hidden=!name.toLowerCase().includes(query.value.trim().toLowerCase()) ||
 (price.value && row.dataset.cost!==price.value) || +row.dataset.n < +min.value;
 if(!row.hidden) count++;
 }}
 document.querySelector('[role=status]').textContent=count+' cards shown · ranked by adjusted lift';
 document.querySelector('.scroll').scrollTop=0;
}}
form.oninput=update; form.onreset=()=>requestAnimationFrame(update); form.onsubmit=e=>e.preventDefault(); update();
</script>"""
    return _page_shell(
        title,
        body,
        extra_styles="""
form {display:flex;flex-wrap:wrap;align-items:center;gap:14px;margin-top:20px}
form .search {margin:0;width:min(100%,310px)}
select,button,input[type=number]{padding:9px;border-radius:8px;border:1px solid var(--border);font:inherit;background:white}
input[type=number]{width:80px}
small{display:block;color:var(--muted);font-size:.8rem}
summary,button{color:var(--accent-dark);font-weight:bold;cursor:pointer}
.scroll{overflow:auto;max-height:75vh}
.scroll table{min-width:790px;overflow:visible;font-variant-numeric:tabular-nums}
.scroll th{z-index:1}
td:nth-child(2){width:28%}
td:last-child{width:15%}
.lift{position:relative;background:#eeeae2;height:6px;margin-top:6px;border-radius:4px}
.lift:after{content:"";position:absolute;left:50%;top:-2px;height:10px;border-left:1px solid #998c7c}
.lift i{position:absolute;background:currentColor;height:6px;border-radius:3px}
td details[open]{max-height:240px;overflow:auto}
""",
    )
