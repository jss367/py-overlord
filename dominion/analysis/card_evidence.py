"""Local, versioned observations. Searches never read evidence to rank players."""

from collections import defaultdict
from contextlib import closing
from dataclasses import asdict
import json
from math import log, sqrt
import os
from pathlib import Path
import sqlite3
from statistics import fmean
import warnings

from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION


def directory():
    return Path(
        os.environ.get(
            "PY_OVERLORD_NOTEBOOK", "~/.local/share/py-overlord/card-notebook"
        )
    ).expanduser()


def board_key(board):
    setup = asdict(board)
    setup["kingdom_cards"] = sorted(setup["kingdom_cards"])
    return json.dumps(setup, sort_keys=True)


def observation(path, board, result):
    """Keep observations for both sides of cross-play and separate validation."""
    target = result.get("target")
    tests = []
    if target:
        for row in result["history"]:
            if row.get("idea"):
                tests.append(
                    dict(
                        idea=row["idea"],
                        plan=row["plan"],
                        stage={
                            0: "Targeted screen",
                            1000: "Refinement",
                            2000: "Finalists",
                        }.get(row["stage"], "Targeted"),
                        games=row["games"],
                        score=row["score"],
                        capped=0,
                    )
                )
        kind = "Targeted"
        reference = target
        winner = result["with_card"]
        validation = result["direct"]
    else:
        kind = result.get("sample", "Manual")
        reference = result["incumbent"]
        winner = result["challenger"]
        validation = result["validation"]
        for stage in result["stages"]:
            for row in stage["matches"]:
                for side in ("left", "right"):
                    idea = row.get(side + "_idea")
                    if idea:
                        score = row["win_share"]
                        if side == "right":
                            score = 1 - score - row["capped"] / row["games"]
                        tests.append(
                            dict(
                                idea=idea,
                                plan=row[side],
                                stage=stage["stage"],
                                games=row["games"],
                                score=score,
                                capped=row["capped"],
                            )
                        )
    # Only credit a validated strategy when the selected candidate retained an
    # explicit hypothesis identity. A similar name is not evidence of lineage.
    for key, label, plan, match in (
        ("winner_idea", "Validation", winner, validation),
        ("winner_idea", "Omission", winner, result.get("omission")),
        ("without_idea", "Alternative", result.get("without"), validation),
    ):
        if result.get(key) and match:
            score = match["win_share"]
            if key == "without_idea":
                score = 1 - score - match["capped"] / match["games"]
            tests.append(
                dict(
                    idea=result[key],
                    plan=plan,
                    stage=label,
                    games=match["games"],
                    score=score,
                    capped=match["capped"],
                )
            )
    return dict(
        board=board_key(board),
        cards=board.kingdom_cards,
        seed=result["seed"],
        kind=kind,
        reference=reference,
        version=result.get("card_knowledge_version"),
        tests=tests,
        winner=winner,
        validation=validation,
        targets=result.get("targets", []),
        promoted=result.get("promoted"),
        target=target,
        omission=result.get("omission"),
        bought=result.get("bought"),
        path=path.resolve().as_uri(),
    )


def confidence(scores):
    """Two-sided Hoeffding bound for independent bounded board scores, per idea."""
    n = len(scores)
    if not n:
        return dict(boards=0, status="Awaiting random boards")
    mean = fmean(scores)
    margin = sqrt(log(40) / (2 * n))
    lower, upper = max(0, mean - margin), min(1, mean + margin)
    status = "Inconclusive"
    if n < 10:
        status = "Preliminary"
    elif lower > 0.5:
        status = "Supported"
    elif upper < 0.5:
        status = "Weakened"
    return dict(boards=n, score=mean, low=lower, high=upper, status=status)


def summarize(records):
    """Average variants within runs and repeated searches within each board."""
    by_idea = defaultdict(lambda: defaultdict(list))
    for record in records:
        if record["version"] != KNOWLEDGE_VERSION or record["kind"] not in (
            "Random",
            "Debt",
        ):
            continue
        runs = defaultdict(list)
        for row in record["tests"]:
            if row["stage"] == "Screen":
                runs[row["idea"]].append(row)
        for idea, rows in runs.items():
            if not any(row["capped"] for row in rows):
                by_idea[idea, record["kind"]][record["board"]].append(
                    fmean(r["score"] for r in rows)
                )
    return {
        key: confidence([fmean(values) for values in boards.values()])
        for key, boards in by_idea.items()
    }


def update(records, root=None):
    """Serialize writers across batch workers and replace the report atomically."""
    from dominion.reporting.card_notebook import render, sync_guides

    root = root or directory()
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "observations.sqlite3", timeout=60)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS runs (identity TEXT PRIMARY KEY, data TEXT NOT NULL)"
        )
        for record in records:
            key = [record[k] for k in ("version", "kind", "board", "seed", "reference")]
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?)",
                (json.dumps(key), json.dumps(record)),
            )
        data = [
            json.loads(row[0])
            for row in db.execute("SELECT data FROM runs ORDER BY rowid DESC")
        ]
        sync_guides(root)
        page = render(data, summarize(data))
        temp = root / "index.tmp"
        temp.write_text(page, encoding="utf-8")
        temp.replace(root / "index.html")
    return root / "index.html"


def collect(path, board, result):
    if os.environ.get("PY_OVERLORD_NOTEBOOK") == "off":
        return
    try:
        update([observation(path, board, result)])
    except (OSError, sqlite3.Error) as error:
        warnings.warn(
            f"Card notebook update failed. Saved search remains at {path}: {error}",
            stacklevel=2,
        )
