"""Rebuild the local card notebook and optionally import saved search directories."""

import argparse
import json
from pathlib import Path

from dominion.analysis.card_evidence import observation, update
from dominion.boards.loader import BoardConfig, load_board


def read(folder, kind=None):
    summary = folder / "summary.json"
    result = folder / "result.json"
    if result.exists():
        row = json.loads(result.read_text())
        if "setup" in row:
            board = BoardConfig(**row["setup"])
        elif summary.exists():
            legacy = json.loads(summary.read_text())
            board = BoardConfig(legacy["cards"])
            row["targets"] = legacy["targets"]
        else:
            board = load_board(row["board"])
        if kind and row.get("blind"):
            row.setdefault("sample", kind)
        return observation(folder / "index.html", board, row)
    row = json.loads(summary.read_text())
    if "target" not in row:
        raise ValueError(f"No complete search in {folder}")
    return observation(summary, BoardConfig(row["cards"]), row)


def imports(roots):
    for root in roots:
        manifest = root / "manifest.json"
        if not manifest.exists():
            yield read(root)
            continue
        config = json.loads(manifest.read_text())
        kind = {"debt": "Debt", "targeted": "Targeted"}.get(
            config.get("mode"), "Random"
        )
        for path in sorted(root.glob("[0-9]*/summary.json")):
            yield read(path.parent, kind)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="*")
    args = parser.parse_args()
    print(update(imports(args.directories)))
