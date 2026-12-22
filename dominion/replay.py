"""Replay locally recorded games affected by engine changes, or check portable fixtures."""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import random
import zlib

import cloudpickle

from dominion.ai.genetic_ai import GeneticAI
from dominion.boards.loader import BoardConfig
from dominion.simulation import evidence
from dominion.simulation.strategy_battle import StrategyBattle


def _play(board, players, seed, *, rng=None, shelters=False, checks="basic", modifiers=None):
    saved = random.getstate()
    try:
        with StrategyBattle(board_config=board, use_shelters=shelters, record=False,
                            log_frequency=0, checks=checks) as battle:
            battle.initial_modifiers = modifiers
            if seed is not None:
                game = battle._run_seeded_game(int(seed), *players, board.kingdom_cards)
            else:
                version, state, gauss = json.loads(zlib.decompress(rng))
                random.setstate((version, tuple(state), gauss))
                game = battle.run_game(*players, board.kingdom_cards)
            return json.loads(json.dumps(asdict(game.outcome)))
    finally:
        random.setstate(saved)


def _load_player(db, key):
    row = db.execute("SELECT snapshot FROM policies WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError(f"Missing policy {key}")
    raw = zlib.decompress(row[0])
    if evidence.digest(raw) != key:
        raise ValueError(f"Damaged policy {key}")
    standard, obj = cloudpickle.loads(raw)
    return GeneticAI(obj) if standard else obj


def _compare(counts, before, after):
    counts["games"] += 1
    counts["different_records"] += before != after
    counts["different_results"] += (
        before["winners"] != after["winners"]
        or (before["termination_reason"] == "turn_limit") != (after["termination_reason"] == "turn_limit")
    )
    counts["capped"] += after["termination_reason"] == "turn_limit"


def recheck(db, current, *, cards=None, force=False):
    """Replay affected setups in original seat order. Never change baseline rows."""
    metadata = json.loads(db.execute("SELECT value FROM metadata").fetchone()[0])
    if metadata["version"] != 1:
        raise ValueError("Unsupported experiment format")
    changed = evidence.affected(metadata["sources"], current) if cards is None else cards
    versions = {}
    counts = Counter()
    for key, data in db.execute("SELECT id,data FROM setups"):
        setup = json.loads(data)
        if not force and changed is not None and changed.isdisjoint(setup["cards"]):
            continue
        # Cache only inputs this setup can use. After a shared engine change,
        # a later fix to an unrelated card should not enqueue this game again.
        names = frozenset(setup["cards"])
        if names not in versions:
            relevant = {
                "shared": current["shared"],
                "modules": {p: v for p, v in current["modules"].items() if not names.isdisjoint(v[1])},
            }
            payload = json.dumps(relevant, sort_keys=True)
            versions[names] = evidence.digest(payload.encode()), payload
        version, payload = versions[names]
        board = BoardConfig(**setup["board"])
        rows = db.execute("""
            SELECT id,seed,rng,outcome FROM games
            WHERE setup=? AND (? OR NOT EXISTS (
                SELECT 1 FROM rechecks WHERE game=games.id AND version=?
            )) ORDER BY id
        """, (key, force, version))
        for number, seed, rng, expected in rows:
            try:
                players = [_load_player(db, p["id"]) for p in setup["players"]]
                actual = _play(board, players, seed, rng=rng, shelters=setup["shelters"],
                               modifiers=setup.get("modifiers"))
                _compare(counts, json.loads(expected), actual)
                with db:
                    db.execute("INSERT OR IGNORE INTO versions VALUES (?,?)", (version, payload))
                    db.execute("INSERT OR IGNORE INTO rechecks(game,version,outcome) VALUES (?,?,?)",
                               (number, version, json.dumps(actual)))
            except Exception as error:
                error.add_note(f"Game {number}, seed {seed}, players {setup['players']}")
                raise
    return counts


def replay_local(*, run=None, cards=None, force=False):
    """Read only this user's private archives. Never accept external database paths."""
    root = evidence.archive_dir()
    current = evidence.sources()
    total = Counter()
    found = False
    failures = []
    for path in sorted(root.glob("*.sqlite3")):
        if run and path.name != run:
            continue
        found = True
        try:
            with closing(evidence.database(path)) as db:
                counts = recheck(db, current, cards=cards, force=force)
        except Exception as error:
            error.add_note(f"Archive {path.name}")
            failures.append(error)
            continue
        if counts:
            print(path.name, dict(counts), flush=True)
            total.update(counts)
    if failures:
        raise ExceptionGroup("Some experiments could not be replayed", failures)
    if run and not found:
        raise ValueError(f"No such local experiment: {run}")
    return total


def replay_fixture(data):
    """Portable CI evidence uses named strategies only, never serialized code."""
    from dominion.strategy.strategy_loader import StrategyLoader
    loader = StrategyLoader()
    counts = Counter()
    for case in data["cases"]:
        board = BoardConfig(**case["board"])
        names = case["players"]
        for row in case["games"]:
            order = names if row["seat"] == 0 else names[::-1]
            players = [GeneticAI(loader.get_strategy(name)) for name in order]
            outcome = _play(board, players, row["seed"], checks="closed")
            _compare(counts, row["expected"], outcome)
            if row["expected"] != outcome:
                print(f"{names}, seed {row['seed']}, seat {row['seat']}: "
                      f"expected {row['expected']}, observed {outcome}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", help="Single local .sqlite3 filename")
    parser.add_argument("--card", action="append", help="Restrict replay to this card, repeatable")
    parser.add_argument("--all", action="store_true", help="Replay even unchanged and previously checked games")
    parser.add_argument("--fixtures", action="store_true", help="Check only the shared JSON regression games")
    args = parser.parse_args()
    if args.fixtures:
        total = Counter()
        for path in sorted(Path("scripts/data/replays").glob("*.json")):
            total.update(replay_fixture(json.loads(path.read_text())))
        print("Shared regression games", dict(total))
        if not total["games"] or total["different_records"]:
            raise SystemExit("Review the changed games before updating the expected outcomes.")
    else:
        if args.all and args.card:
            parser.error("--all and --card cannot be combined")
        cards = set(args.card) if args.card else None
        if cards and not cards <= evidence.CARD_TYPES.keys():
            parser.error("Unknown card name")
        total = replay_local(run=args.run, cards=cards, force=args.all)
        print("Local replay", dict(total) or "no pending games")


if __name__ == "__main__":
    main()
