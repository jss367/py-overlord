"""Run resumable, independent blind searches and refresh a local ranking."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import random
import runpy
import traceback

from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION
from dominion.cards.allies._split_base import AlliesSplitCard
from dominion.cards.base_card import CardType
from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.cards.registry import get_card
from dominion.cards.split_pile import SplitPileMixin
from dominion.reporting.optimal_coverage import kingdom_cards
from dominion.search import run


def pool(*, include_debt=False):
    # Ten standalone piles, normal starts, no required setup choices.
    excluded = {"Black Market", "Young Witch", "Ferryman", "Riverboat"}
    names = []
    for name in sorted(kingdom_cards() - SECOND_EDITION_REMOVED_CARDS - excluded):
        card = get_card(name)
        if (
            card.cost.potions
            or (card.cost.debt and not include_debt)
            or card.is_omen
            or card.is_liaison
            or card.heirloom
            or isinstance(card, (SplitPileMixin, AlliesSplitCard))
            or {CardType.KNIGHT, CardType.CASTLE} & set(card.types)
        ):
            continue
        names.append(name)
    return names


def search(folder, cards, seed, *, sample="Random"):
    folder.mkdir(parents=True, exist_ok=True)
    board = folder / "kingdom.txt"
    board.write_text("\n".join(cards) + "\n")
    os.environ["PY_OVERLORD_RECORD"] = "0"
    with (folder / "search.log").open("w") as log, redirect_stdout(log):
        result = run(
            board,
            folder,
            blind=True,
            sample=sample,
            seed=seed,
            search_games=1000,
            validation_pairs=100,
            workers=1,
        )
    player = runpy.run_path(str(folder / "strategy.py"))["create_recommendation"]()
    targets = sorted(
        {rule.card_name for rule in player.gain_priority}.intersection(cards)
    )
    row = dict(
        seed=seed,
        cards=cards,
        targets=targets,
        label=result["challenger"],
        promoted=result["promoted"],
        validation=result["validation"],
        games=result["search_games"] + result["validation"]["games"],
    )
    write_json(folder / "summary.json", row)
    return row


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.replace(path)


def refresh(root, results, total, failures):
    from dominion.reporting.card_rankings import random_report

    temp = root / f"ranking-{os.getpid()}.tmp"
    temp.write_text(random_report(results, total, failures))
    temp.replace(root / "ranking.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--boards", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if args.boards < 1 or args.workers < 1:
        parser.error("Choose positive board and worker counts")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifest = root / "manifest.json"
    config = dict(
        card_knowledge_version=KNOWLEDGE_VERSION,
        pool=pool(),
        seed=args.seed,
        boards=args.boards,
        search_games=1000,
        validation_pairs=100,
    )
    if manifest.exists() and json.loads(manifest.read_text()) != config:
        parser.error("Run configuration changed. Use a new output folder.")
    write_json(manifest, config)
    results = {}
    failures = set()
    # Replacement seeds follow the original sequence. Limit retries so a
    # systematic simulator failure cannot consume an unlimited budget.
    limit = args.boards + max(10, args.boards // 10)
    pending = []
    for seed in range(args.seed, args.seed + limit):
        folder = root / str(seed)
        summary = folder / "summary.json"
        if summary.exists():
            results[seed] = json.loads(summary.read_text())
        elif (folder / "error.txt").exists():
            failures.add(seed)
        else:
            pending.append(seed)
    refresh(root, results, args.boards, failures)
    if args.report_only or len(results) >= args.boards:
        return
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        while pending and len(results) < args.boards:
            count = args.boards - len(results)
            seeds, pending = pending[:count], pending[count:]
            futures = {}
            for seed in seeds:
                cards = sorted(random.Random(seed).sample(config["pool"], 10))
                futures[executor.submit(search, root / str(seed), cards, seed)] = seed
            for future in as_completed(futures):
                seed = futures[future]
                try:
                    results[seed] = future.result()
                except BrokenProcessPool, OSError:
                    raise
                except Exception:
                    # Keep the traceback for each failed simulation. A dead
                    # executor or storage failure must stop the whole run.
                    folder = root / str(seed)
                    folder.mkdir(exist_ok=True)
                    (folder / "error.txt").write_text(traceback.format_exc())
                    failures.add(seed)
                    print(f"Excluded seed {seed}. See {folder}/error.txt", flush=True)
                else:
                    print(f"{len(results)}/{args.boards} completed {seed}", flush=True)
                if len(results) <= 10 or len(results) % 10 == 0:
                    refresh(root, results, args.boards, failures)
    refresh(root, results, args.boards, failures)
    if len(results) != args.boards:
        raise SystemExit("Replacement limit reached. Inspect the failed searches.")


if __name__ == "__main__":
    main()
