"""Machine-local, append-only experiment evidence for the battle engine.

The policy store contains executable Python snapshots. Only use this user's
private directory, never an archive in a checkout or a downloaded artifact.
The portable CI fixtures use registered names and plain JSON exclusively.
"""

from dataclasses import asdict
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import sqlite3
import subprocess
import sys
import uuid
import zlib

import cloudpickle

from dominion.cards.registry import CARD_TYPES

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources(root=ROOT):
    """Hash shared logic together, and individual card modules separately."""
    cards = {}
    for name, cls in CARD_TYPES.items():
        path = cls.__module__.replace(".", "/") + ".py"
        cards.setdefault(path, []).append(name)
    shared = hashlib.sha256()
    modules = {}
    for package in ("dominion", "generated_strategies"):
        for path in sorted((root / package).rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            if relative.startswith("dominion/reporting/"):
                continue
            data = path.read_bytes()
            if relative in cards:
                modules[relative] = [digest(data), sorted(cards[relative])]
            else:
                shared.update(relative.encode() + b"\0" + data + b"\0")
    return {"shared": shared.hexdigest(), "modules": modules}


def affected(old, new):
    """None denotes all boards. Account for removed and renamed cards."""
    if old["shared"] != new["shared"]:
        return None
    a, b = old["modules"], new["modules"]
    names = set()
    for path in a.keys() | b.keys():
        if a.get(path) != b.get(path):
            for entry in (a.get(path), b.get(path)):
                if entry:
                    names.update(entry[1])
    return names


def archive_dir():
    return Path.home() / ".local" / "state" / "py-overlord" / "experiments"


def _private(path):
    if path.is_symlink() or (path.stat().st_mode & 0o077) or (
        hasattr(os, "getuid") and path.stat().st_uid != os.getuid()
    ):
        raise PermissionError(f"Expected a private archive owned by the current user: {path}")


def database(path):
    _private(path.parent)
    _private(path)
    db = sqlite3.connect(path, timeout=60)
    db.execute("PRAGMA synchronous=NORMAL")
    return db


@lru_cache(maxsize=1)
def provenance():
    revision = None
    if (ROOT / ".git").exists():
        revision = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
    return dict(version=1, revision=revision, sources=sources(), python=platform.python_version(),
                cloudpickle=cloudpickle.__version__, entry=Path(sys.argv[0]).name,
                hash_seed=os.environ.get("PYTHONHASHSEED"))


def new_archive():
    root = archive_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(root)
    path = root / (uuid.uuid4().hex + ".sqlite3")
    path.touch(mode=0o600, exist_ok=False)
    db = database(path)
    try:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE metadata (value TEXT NOT NULL, started TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE policies (id TEXT PRIMARY KEY, snapshot BLOB NOT NULL);
            CREATE TABLE setups (id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE games (
                id INTEGER PRIMARY KEY, setup TEXT NOT NULL, seed TEXT, rng BLOB,
                outcome TEXT NOT NULL, CHECK ((seed IS NULL) != (rng IS NULL))
            );
            CREATE INDEX games_by_setup ON games(setup);
            CREATE TABLE versions (id TEXT PRIMARY KEY, sources TEXT NOT NULL);
            CREATE TABLE rechecks (
                game INTEGER NOT NULL, version TEXT NOT NULL, outcome TEXT NOT NULL,
                checked TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (game, version)
            );
        """)
        with db:
            db.execute("INSERT INTO metadata(value) VALUES (?)", (json.dumps(provenance()),))
    finally:
        db.close()
    return path


class Recorder:
    """One connection per process. Workers share their parent's run id."""

    def __init__(self, path):
        self.db = database(path)
        self.saved = set()

    def close(self):
        self.db.close()

    def capture(self, ais, seed, *, rng_state=None):
        # Freeze before installing decision observers or changing rule state.
        rng = None if seed is not None else zlib.compress(json.dumps(rng_state or random.getstate()).encode())
        players = []
        for ai in ais:
            # GeneticAI._name contains a process-specific object id.
            from dominion.ai.genetic_ai import GeneticAI
            standard = type(ai) is GeneticAI and set(vars(ai)) == {"_name", "strategy"}
            obj = ai.strategy if standard else ai
            blob = cloudpickle.dumps((standard, obj))
            key = digest(blob)
            if key not in self.saved:
                compressed = zlib.compress(blob, level=1)
                with self.db:
                    self.db.execute("INSERT OR IGNORE INTO policies VALUES (?,?)", (key, compressed))
                self.saved.add(key)
            players.append({"name": getattr(obj, "name", type(obj).__name__), "id": key})
        return players, None if seed is None else str(seed), rng

    def finish(self, start, board, shelters, cards, outcome, *, modifiers=None):
        players, seed, rng = start
        data = json.dumps(dict(board=asdict(board), shelters=shelters, players=players,
                               cards=sorted(cards), modifiers=modifiers), sort_keys=True)
        setup = digest(data.encode())
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO setups VALUES (?,?)", (setup, data))
            self.db.execute("INSERT INTO games(setup,seed,rng,outcome) VALUES (?,?,?,?)",
                            (setup, seed, rng, json.dumps(asdict(outcome))))


def dependencies(state):
    """Include hidden pile members, starting cards and setup-only targets."""
    names = set(state.supply) | set(state.black_market_deck)
    for members in state.pile_order.values():
        names.update(members)
    for player in state.players:
        names.update(card.name for card in player.all_cards())
    names.update(card.name for card in state.trash)
    for way in state.ways:
        if getattr(way, "set_aside_card", None):
            names.add(way.set_aside_card.name)
    if state.riverboat_set_aside:
        names.add(state.riverboat_set_aside.name)
    return names


@lru_cache(maxsize=1)
def _direct_recorder(pid):
    # A fresh connection after fork. Standalone research workers don't share
    # a BattleSpec, so each process gets its own archive.
    return Recorder(new_archive())


class DirectGame:
    """Capture two-player studies that run the phase loop without StrategyBattle."""

    def __init__(self, kingdom, shelters, events, projects, ways, allies, prophecy,
                 riverboat, landmarks, traits, reduction):
        from dominion.boards.loader import BoardConfig

        self.rng = random.getstate()
        self.shelters = shelters
        self.riverboat = riverboat.name if riverboat else None
        self.board = BoardConfig(
            [c.name for c in kingdom],
            events=[e.name for e in events or []],
            projects=[p.name for p in projects or []],
            ways=[f"{w.name} ({w.set_aside_card.name})" if w.name == "Way of the Mouse"
                  else w.name for w in ways or []],
            landmarks=[f"{m.name} ({m.chosen_pile})" if getattr(m, "chosen_pile", None)
                       else m.name for m in landmarks or []],
            allies=[a.name for a in allies or []], traits=traits or {},
            prophecy=prophecy.name if prophecy else None, card_cost_reduction=reduction,
        )
        self.start = None

    def begin(self, state):
        recorder = _direct_recorder(os.getpid())
        self.start = recorder.capture([p.ai for p in state.players], None, rng_state=self.rng)
        self.cards = dependencies(state)
        self.modifiers = {
            "riverboat": self.riverboat,
            "projects": [[project.name for project in p.projects] for p in state.players],
            "inheritance": [p.inherited_action_name for p in state.players],
        }

    def observe(self, state):
        from dominion.game.invariants import check_outcome, check_resources
        check_resources(state)
        if state.phase != "start" or not state.is_game_over():
            return
        from dominion.game.outcome import GameOutcome
        outcome = GameOutcome.from_state(state)
        check_outcome(outcome)
        _direct_recorder(os.getpid()).finish(
            self.start, self.board, self.shelters, self.cards | dependencies(state), outcome,
            modifiers=self.modifiers,
        )
        state._direct_game = None
