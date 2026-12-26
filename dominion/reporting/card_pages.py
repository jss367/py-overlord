"""Static Kingdom card pages built from the reviewed aggregate snapshot only."""

from collections import defaultdict
from html import escape
import json
from pathlib import Path

from dominion.analysis.card_knowledge import CARD_KNOWLEDGE, KNOWLEDGE_VERSION
from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.cards.registry import get_card
from dominion.reporting.card_notebook import catalog
from dominion.reporting.strategy_links import card_filename

SNAPSHOT = Path(__file__).resolve().parents[2] / "scripts/data/card_results.json"


def price(card):
    cost = card.cost
    parts = []
    if cost.coins or not (cost.debt or cost.potions):
        parts.append(f"${cost.coins}")
    if cost.potions:
        parts.append(f"{cost.potions} Potion")
    if cost.debt:
        parts.append(f"{cost.debt} Debt")
    return " + ".join(parts)


def page(title, body):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · Dominion cards</title><link rel="stylesheet" href="cards.css"></head>
<body><main><nav><a href="../index.html">Home</a><a href="index.html">Cards</a>
<a href="../strategies/index.html">Strategies</a><a href="../boards/index.html">Boards</a>
<a href="../strategies/card-rankings.html">Card rankings</a></nav>
{body}
</main></body></html>
"""


def results(data):
    rows = []
    for kind, label in (("Random", "Random kingdoms"), ("Debt", "Kingdoms with Debt")):
        if n := data.get(kind):
            selected = data[kind + " selected"]
            rows.append(
                f"<tr><th>{label}</th><td>{selected} of {n}</td><td>{selected / n:.1%}</td></tr>"
            )
    body = ""
    if rows:
        body = f"""<h2>How often was it recommended?</h2>
<table><thead><tr><th>Sample</th><th>Selected</th><th>Rate</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p>Counts final plans that targeted this purchase when available. A planned purchase may never happen.</p>"""
    if t := data.get("targeted"):
        body += f"""<h2>Did buying it help?</h2>
<p>Across {t["runs"]} searches, the targeting plan bought the card in {t["bought"]:,} of {t["games"]:,} games against an alternative.</p>
<table><thead><tr><th>Opponent</th><th>Average score</th></tr></thead><tbody>
<tr><th>Independently selected alternative</th><td>{t["alternative"]:.1%}</td></tr>
<tr><th>Same plan with this purchase disabled</th><td>{t["omission"]:.1%}</td></tr></tbody></table>
<p>Each opponent could still gain the card for free. A score of 50% is even. Ties count half.</p>"""
    return body or "<p>There are no published search results for this card yet.</p>"


def lessons(ideas, data):
    out = []
    for idea in ideas:
        scores = []
        for kind, s in data.get("screens", {}).get(idea.proposal, {}).items():
            unit = "kingdom" if s["boards"] == 1 else "kingdoms"
            scores.append(f"""<p><b>{escape(kind)} · {escape(s["status"])}</b> · {s["boards"]} {unit}
            · {s["score"]:.1%} against Big Money · 95% range {s["low"]:.1%}–{s["high"]:.1%}</p>""")
        detail = "".join(scores) or "<p>No eligible screens for this version yet.</p>"
        out.append(f"""<article><h3>{escape(idea.proposal)}</h3>
<p>{escape(idea.evidence)}</p><small>Guide confidence · {escape(idea.confidence)}</small>{detail}</article>""")
    return "<h2>Ideas the search tests</h2>" + "".join(out) if out else ""


def links(title, entries):
    if not entries:
        return ""
    items = "".join(
        f'<li><a href="{escape(url)}">{escape(label)}</a></li>'
        for url, label in entries
    )
    return f"<h2>{title}</h2><ul>{items}</ul>"


def index(rows, expansions, snapshot):
    options = "".join(f"<option>{escape(n)}</option>" for n in sorted(expansions))
    totals = snapshot["totals"]
    return page(
        "Cards",
        f"""<header><small>Dominion · {len(rows)} Kingdom cards</small><h1>Cards</h1>
<p>Explore card costs, strategies and simulator results. Includes historical cards for older kingdoms.</p>
<a href="../strategies/simulation-rankings.html">Simulation rankings</a> · <a href="#methods">Results updated {escape(snapshot["updated"])} · Methods</a></header>
<div class="filters"><input id="query" type="search" aria-label="Search cards" placeholder="Find a card or type">
<select id="expansion" aria-label="Expansion"><option value="">All expansions</option>{options}</select>
<select id="evidence" aria-label="Evidence"><option value="">All cards</option><option value="guide">With guides</option>
<option value="study">Purchase studies</option><option value="idea">Search hypotheses</option><option value="current">Current editions</option></select></div>
<p id="count" aria-live="polite">{len(rows)} cards</p><div id="grid">{"".join(rows)}</div>
<section id="methods"><h2>How to read the results</h2>
<p>This snapshot includes {totals.get("Random", 0):,} random searches, {totals.get("Debt", 0):,} searches with one Debt pile and {totals.get("Targeted", 0):,} targeted purchase comparisons. Samples include earlier search versions. Counts are per completed search. Failed attempts are excluded.</p>
<p>Targeted scores average each run equally. The alternatives cannot buy the card. The unchanged plan may still depend on it, so compare both opponents before drawing conclusions.</p>
<p>Guide confidence reflects the original evidence. Screen scores measure a whole plan against Big Money, including losing candidates. For the current library we average variants within each run, then runs within each kingdom. Capped screens are excluded. Fewer than ten kingdoms is preliminary. A 95% Hoeffding range wholly above or below 50% supports or weakens a proposal. Otherwise the result is inconclusive. This assumes independent kingdoms and does not adjust for multiple comparisons or repeated checks.</p>
<a href="#query">Back to search</a></section>
<script>
const q=document.querySelector('#query'), expansion=document.querySelector('#expansion'), evidence=document.querySelector('#evidence');
const cards=[...document.querySelectorAll('#grid a')];
function filter(){{
 let count=0;
 for(const card of cards){{
  card.hidden=!(card.textContent.toLowerCase().includes(q.value.toLowerCase().trim()) &&
   (!expansion.value||card.dataset.set===expansion.value) && card.dataset.tags.includes(evidence.value));
  if(!card.hidden)count++;
 }}
 document.querySelector('#count').textContent=count===0?'No matching cards':count===1?'1 card':count+' cards';
}}
for(const field of [q,expansion,evidence])field.addEventListener('input',filter);
window.addEventListener('pageshow',filter);
</script>""",
    )


def render_cards(folder, boards):
    cards, guides = catalog()
    snapshot = json.loads(SNAPSHOT.read_text())
    folder.mkdir(parents=True, exist_ok=True)
    paths = []

    def write(name, content):
        path = folder / name
        path.write_text(content, encoding="utf-8")
        paths.append(path)

    write("cards.css", Path(__file__).with_name("cards.css").read_text())
    # Imported here because catalog_pages imports this module lazily.
    from dominion.reporting.catalog_pages import _available_board_cards

    directory = defaultdict(list)
    for board in boards:
        for name in sorted(_available_board_cards(board)):
            directory[name].append(
                ("../boards/" + board.page_path.as_posix(), board.display_name)
            )
    ideas = defaultdict(list)
    for idea in CARD_KNOWLEDGE:
        ideas[idea.card].append(idea)

    rows = []
    names = list(cards)
    if len({card_filename(n) for n in names} | {"index.html"}) != len(names) + 1:
        raise ValueError("Card page filename collision")
    for i, (name, info) in enumerate(cards.items()):
        card = get_card(name)
        data = snapshot["cards"].get(name, {}).copy()
        if snapshot["version"] != KNOWLEDGE_VERSION:
            data.pop("screens", None)
        expansion = escape(info["expansion"])
        types = " · ".join(t.value.title() for t in card.types)
        old = name in SECOND_EDITION_REMOVED_CARDS
        tags = " ".join(
            tag
            for tag, enabled in (
                ("guide", info["guides"]),
                ("idea", ideas[name]),
                ("study", data.get("targeted")),
                ("current", not old),
            )
            if enabled
        )
        label = " · Retired" if old else ""
        cost = price(card)
        rows.append(f"""<a href="{card_filename(name)}" data-set="{expansion}" data-tags="{tags}">
<small>{expansion}{label}</small><b>{escape(name)}</b><span>{cost} · {types}</span></a>""")
        before, after = names[i - 1], names[(i + 1) % len(names)]
        related = [("../strategies/" + f, guides[f]) for f in info["guides"]]
        write(
            card_filename(name),
            page(
                name,
                f"""<header><small>{expansion}{label}</small>
<h1>{escape(name)}</h1><p><strong>{cost}</strong> · {types}</p></header>
{lessons(ideas[name], data)}
{results(data)}
<p><a href="index.html#methods">Snapshot date and methods</a></p>
{links("Related guides", related)}
{links("Boards with this pile", directory[name])}
<footer><a href="{card_filename(before)}">← {escape(before)}</a><a href="{card_filename(after)}">{escape(after)} →</a></footer>""",
            ),
        )
    write("index.html", index(rows, {c["expansion"] for c in cards.values()}, snapshot))
    return paths
