"""Export only aggregate counts and scores from a local notebook for public review."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
from statistics import fmean

from dominion.analysis.card_evidence import directory, summarize
from dominion.analysis.card_knowledge import CARD_KNOWLEDGE, KNOWLEDGE_VERSION
from dominion.reporting.optimal_coverage import kingdom_cards

SNAPSHOT = Path("scripts/data/card_results.json")


def aggregate(rows):
    """Construct a fresh document with public card names and fixed fields only."""
    # The notebook also contains smoke tests from its own validation runs.
    rows = [
        row for row in rows
        if not any(part.startswith("notebook-validation-") for part in Path(row.get("path", "")).parts)
    ]
    names = kingdom_cards()
    counts = defaultdict(Counter)
    studies = defaultdict(list)
    totals = Counter()
    for row in rows:
        kind = row["kind"]
        if kind in ("Random", "Debt"):
            totals[kind] += 1
            for name in names.intersection(row["cards"]):
                counts[name][kind] += 1
                counts[name][kind + " selected"] += int(name in row["targets"])
        elif kind == "Targeted" and row["target"] in names:
            totals[kind] += 1
            studies[row["target"]].append(row)

    cards = {name: dict(counts[name]) for name in names if counts.get(name)}
    for name, trials in studies.items():
        cards.setdefault(name, {})["targeted"] = dict(
            runs=len(trials),
            games=sum(int(t["validation"]["games"]) for t in trials),
            bought=sum(int(t["bought"]) for t in trials),
            alternative=fmean(t["validation"]["win_share"] for t in trials),
            omission=fmean(t["omission"]["win_share"] for t in trials),
        )
    scores = summarize(rows)
    for idea in CARD_KNOWLEDGE:
        for kind in ("Random", "Debt"):
            if stats := scores.get((idea.proposal, kind)):
                cards.setdefault(idea.card, {}).setdefault("screens", {}).setdefault(
                    idea.proposal, {}
                )[kind] = stats
    return dict(version=KNOWLEDGE_VERSION, totals=dict(totals), cards=cards)


def export(database, output):
    with closing(
        sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        rows = [
            json.loads(data)
            for (data,) in db.execute("SELECT data FROM runs ORDER BY identity")
        ]
    result = aggregate(rows)
    if not result["totals"]:
        raise ValueError("No public experiments in this notebook")
    if output.exists():
        previous = json.loads(output.read_text())
        previous.pop("updated")
        if result == previous:
            return False
        if any(result["totals"].get(k, 0) < v for k, v in previous["totals"].items()):
            raise ValueError("Notebook has fewer results than the published sample")
    result["updated"] = date.today().isoformat()
    output.write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", type=Path, default=directory() / "observations.sqlite3"
    )
    args = parser.parse_args()
    print("Updated" if export(args.database, SNAPSHOT) else "Unchanged", SNAPSHOT)
