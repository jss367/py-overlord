"""Two independent experiments on random boards, with resumable results."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from copy import deepcopy
from html import escape
import json
from pathlib import Path
import random
from statistics import fmean
import traceback

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.card_evidence import collect
from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION
from dominion.analysis.challengers import (
    Candidate,
    distinct,
    diverse_leaders,
    money_control,
    opening_candidates,
    refinements,
)
from dominion.analysis.challenge_matches import Match, verdict
from dominion.analysis.seed_stats import t_interval
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import _page_shell
from dominion.simulation.strategy_battle import StrategyBattle
from scripts.search_random_kingdoms import pool, search, write_json

TARGETS = (
    "Peddler",
    "King's Court",
    "Daimyo",
    "City Quarter",
    "Haggler",
    "Chapel",
    "Mastermind",
    "Highway",
)


def match(battle, left, right, target, seed, pairs, *, restrict_left=False):
    """Play both seats of each shuffle. Restrict only the specified player's buys."""
    shares, margins = [], []
    ties = bought = 0
    for i in range(pairs):
        scores = []
        for seat in (0, 1):
            random.seed(seed + i)
            battle._game_seed = seed + i
            a, b = GeneticAI(deepcopy(left.player)), GeneticAI(deepcopy(right.player))
            b.excluded_purchase = target
            if restrict_left:
                a.excluded_purchase = target
            a.purchase_audit = []
            b.purchase_audit = []
            players = (b, a) if seat else (a, b)
            game = battle.run_game(*players, battle.kingdom_cards)
            if game.outcome.truncated:
                raise ValueError(f"Turn limit at shuffle {seed + i}")
            if target in b.purchase_audit or (
                restrict_left and target in a.purchase_audit
            ):
                raise AssertionError("Forbidden purchase")
            bought += target in a.purchase_audit
            scores.append(game.outcome.win_share(seat))
            ties += game.outcome.result_for(seat) == "tie"
            margins.append(game.outcome.scores[seat] - game.outcome.scores[1 - seat])
        shares.append(fmean(scores))
    return Match(tuple(shares), fmean(margins), ties, 0), bought


def tournament(battle, target, seed, pairs=100):
    """Search both classes, including refinements, against the same controls."""
    board = battle.board_config
    money = Candidate("baseline", "Big Money", money_control(board))
    rng = random.Random(seed)
    base = seed * 100000
    history = []

    def evaluate(candidates, offset, opponents, count):
        ranked = {True: [], False: []}
        for c in candidates:
            uses = any(r.card_name == target for r in c.player.gain_priority)
            results = [
                match(
                    battle,
                    c,
                    op,
                    target,
                    base + offset + i * 100,
                    count,
                    restrict_left=not uses,
                )
                for i, op in enumerate(opponents)
            ]
            score = fmean(m.share for m, _ in results)
            history.append(
                dict(
                    plan=c.label,
                    idea=c.idea,
                    stage=offset,
                    target=uses,
                    score=score,
                    purchases=sum(n for _, n in results),
                    games=2 * count * len(results),
                )
            )
            # Prefer plans observed to buy the target, but retain boards
            # where all targeting plans fail to do so.
            active = not uses or any(n for _, n in results)
            ranked[uses].append(((active, score), c))
        return {
            key: [c for _, c in sorted(rows, key=lambda x: x[0], reverse=True)]
            for key, rows in ranked.items()
        }

    initial = list(distinct(opening_candidates(board, money.player, rng), money.player))
    first = evaluate([money, *initial], 0, [money], 3)
    leaders = first[True][:4] + first[False][:4]
    variants = list(distinct(refinements(board, leaders, rng), money.player))
    second = evaluate(
        [money, *distinct([*leaders, *variants], money.player)], 1000, [money], 4
    )
    finalists = [c for arm in (True, False) for c in diverse_leaders(second[arm], 3)]
    final = evaluate(finalists, 2000, [money, second[False][0]], 12)
    if not all(final.values()):
        raise ValueError("No qualifying finalist")
    with_card, without = final[True][0], final[False][0]
    # Freeze both policies before either held-out comparison.
    direct, bought = match(battle, with_card, without, target, base + 10000, pairs)
    omission, same_bought = match(
        battle, with_card, with_card, target, base + 20000, pairs
    )
    return dict(
        cards=board.kingdom_cards,
        card_knowledge_version=KNOWLEDGE_VERSION,
        target=target,
        seed=seed,
        with_card=with_card.label,
        winner_idea=with_card.idea,
        without_idea=without.idea,
        without=without.label,
        direct=verdict(direct),
        omission=verdict(omission),
        bought=bought,
        same_bought=same_bought,
        history=history,
        games=sum(r["games"] for r in history) + 4 * pairs,
    )


def simulate(folder, mode, target, cards, seed):
    folder.mkdir(exist_ok=True)
    if mode == "debt":
        return search(folder, cards, seed, sample="Debt")
    with StrategyBattle(
        board_config=BoardConfig(cards), record=False, log_frequency=0
    ) as battle:
        result = tournament(battle, target, seed)
    write_json(folder / "summary.json", result)
    collect(folder / "summary.json", BoardConfig(cards), result)
    return result


def sample(pool_names, target, seed):
    return sorted(
        [target, *random.Random(seed).sample([c for c in pool_names if c != target], 9)]
    )


def report(root, config, rows, errors):
    debt = config["mode"] == "debt"
    title = "Debt card search" if debt else "Eight purchase experiments"
    text = (
        "One Debt card per board with nine coin piles. Each blind search uses 1,000 games and "
        "200 fresh validation games against Big Money. Selection counts purchase priorities in the final recommendation, including fallbacks."
        if debt
        else "Each target shares a board with nine random coin piles. The first score is against a separately selected plan barred from buying the card. The second faces a copy of the selected plan with that purchase barred. Free gains remain legal. Bought counts games with an actual purchase in the first comparison. Each comparison uses 100 fresh shuffles played in both seats. Ranges are descriptive 95% intervals across boards, with no correction for multiple comparisons."
    )
    headings = (
        "<th>Selected</th>"
        if debt
        else "<th>Bought in games</th><th>Against alternative</th><th>Against omission</th>"
    )

    def score(records, key):
        values = [r[key]["win_share"] for r in records]
        if not values:
            return "—"
        interval = ""
        if len(values) > 1:
            lo, hi = t_interval(values)
            interval = f" ({max(0, lo):.1%}–{min(1, hi):.1%})"
        return f"{fmean(values):.1%}{interval}"

    body = []
    for target in config["targets"]:
        records = [
            rows[k]
            for k in sorted(rows)
            if (target in rows[k]["cards"] if debt else rows[k]["target"] == target)
        ]
        links = []
        for r in records:
            page = "index.html" if debt else "summary.json"
            label = (
                ("Selected" if target in r["targets"] else "Skipped")
                if debt
                else f"{r['direct']['win_share']:.1%} / {r['omission']['win_share']:.1%}"
            )
            plans = (
                ""
                if debt
                else f"<br>{escape(r['with_card'])} vs. {escape(r['without'])}"
            )
            links.append(
                f'<a href="{r["seed"]}/{page}">{r["seed"]}</a> · {label}{plans}'
            )
        if debt:
            values = f"<td>{sum(target in r['targets'] for r in records)} / {len(records)}</td>"
        else:
            values = f"<td>{sum(r['bought'] for r in records)} / {200 * len(records)}</td><td>{score(records, 'direct')}</td><td>{score(records, 'omission')}</td>"
        body.append(
            f"<tr><td><details><summary>{escape(target)}</summary>{'<br>'.join(links)}</details></td><td>{len(records)}</td>{values}</tr>"
        )
    failed = " ".join(f'<a href="{s}/error.txt">{s}</a>' for s in sorted(errors))
    html = _page_shell(
        title,
        f"""<header class="hero"><h1>{title}</h1>
    <p>{len(rows)} of {config["boards"] * len(config["targets"])} boards · {sum(r["games"] for r in rows.values()):,} games</p>
    <p>{text}</p><p>Expand a card to inspect results. Refresh for progress.</p></header>
    <div style="overflow:auto"><table><thead><tr><th>Card</th><th>Boards</th>{headings}</tr></thead><tbody>{"".join(body)}</tbody></table></div>
    <p>{len(errors)} excluded attempts {failed}</p><a href="manifest.json">Sampling plan</a>""",
        extra_styles="td:first-child{width:26%} summary{cursor:pointer;font-weight:bold} table{min-width:700px}",
    )
    (root / "index.tmp").write_text(html)
    (root / "index.tmp").replace(root / "index.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["debt", "targeted"])
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--boards", type=int, default=32, help="Successful boards per card"
    )
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if min(args.boards, args.workers) < 1:
        parser.error("Positive counts required")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    debt = args.mode == "debt"
    targets = (
        [n for n in pool(include_debt=True) if get_card(n).cost.debt]
        if debt
        else list(TARGETS)
    )
    base = 41000000 if debt else 51000000
    config = dict(
        card_knowledge_version=KNOWLEDGE_VERSION,
        mode=args.mode, targets=targets, boards=args.boards, pool=pool(), seed=base
    )
    manifest = root / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()) != config:
        parser.error("Run settings changed. Use another output directory.")
    write_json(manifest, config)
    rows = {}
    errors = set()
    jobs = []
    for j in range(args.boards):
        for i, target in enumerate(targets):
            seed = base + (j * len(targets) + i) * 10
            for attempt in range(seed, seed + 10):
                folder = root / str(attempt)
                if (folder / "summary.json").exists():
                    rows[attempt] = json.loads((folder / "summary.json").read_text())
                    break
                if (folder / "error.txt").exists():
                    errors.add(attempt)
                    continue
                jobs.append((attempt, target, seed + 10))
                break
    report(root, config, rows, errors)
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        while jobs:
            futures = {
                executor.submit(
                    simulate,
                    root / str(s),
                    args.mode,
                    t,
                    sample(config["pool"], t, s),
                    s,
                ): (s, t, end)
                for s, t, end in jobs
            }
            jobs = []
            for f in as_completed(futures):
                s, t, end = futures[f]
                try:
                    rows[s] = f.result()
                except BrokenProcessPool, OSError:
                    raise
                except Exception:
                    (root / str(s) / "error.txt").write_text(traceback.format_exc())
                    errors.add(s)
                    if s + 1 < end:
                        jobs.append((s + 1, t, end))
                print(
                    f"{s} {t} · {len(rows)} complete · {len(errors)} excluded",
                    flush=True,
                )
                report(root, config, rows, errors)
    if len(rows) != args.boards * len(targets):
        raise SystemExit("Exceeded replacement limit")


if __name__ == "__main__":
    main()
