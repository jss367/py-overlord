"""Search for an improvement over a fixed incumbent on a supplied board.

Run with python -m dominion.search --board boards/suzhou.txt --workers 8
"""

import argparse
from copy import deepcopy
from dataclasses import asdict
from itertools import combinations
import json
from pathlib import Path
import random
from statistics import fmean

from dominion.analysis.adaptive_refinement import refine_finalists
from dominion.analysis.blind_playoff import refinement_parents, select_with_rivals
from dominion.analysis.challenge_matches import compare_control, play_matches, verdict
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
from dominion.analysis.strategy_library import find_compatible_strategies
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import render_search_page
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.strategy_battle import StrategyBattle


# Reserve separate seed ranges and a percentage of the selection pairs.
# Automatic library tournaments can occupy one additional range.
_ADAPTIVE_ROUNDS = {"Explore": (5, 5), "Develop": (6, 4)}


def library_players(board):
    """Only nominate policies whose referenced kingdom piles are available."""
    kingdom = {get_card(name).name for name in board.kingdom_cards}
    entries = find_compatible_strategies(kingdom, min_overlap=1, top_k=None)
    landscapes = set(
        board.landmarks + board.events + board.ways + board.allies + board.projects
    )
    players = []
    for entry in entries:
        if entry.missing_cards:
            continue
        player = entry.factory()
        if set(player.landscapes) - landscapes:
            continue
        if any(rule.way_name not in landscapes for rule in player.way_policy):
            continue
        players.append(Candidate("library", entry.spec, player))
    return list(distinct(players, money_control(board)))[:5]


def run_seed_base(seed: int) -> int:
    """Reserve ten disjoint million-pair ranges for selection and evaluation."""
    return (seed + 1) * 10_000_000


class Search:
    """Keep selection games separate from one final test of the saved policy."""

    def __init__(
        self,
        battle,
        seed,
        pairs,
        *,
        blind=False,
        classic=False,
        card_knowledge=True,
        money_shortlist=False,
        original_plans=False,
        chained_draw=True,
        scoring=True,
        spare_buys=True,
        diverse_parents=True,
        novel_purchases=False,
        near_ties=True,
        fixed_refinement=False,
        search_games=None,
    ):
        if seed < 0 or not 1 <= pairs <= 10000:
            raise ValueError("Use a nonnegative seed and 1 to 10,000 screening pairs")
        self.battle = battle
        self.board = battle.board_config
        self.rng = random.Random(seed)
        self.pairs = pairs
        self.classic = classic
        self.card_knowledge = card_knowledge and not classic
        self.blind_playoff = blind and not classic
        if money_shortlist and not self.blind_playoff:
            raise ValueError("--money-shortlist requires --blind without --classic")
        self.use_rivals = self.blind_playoff and not money_shortlist
        self.expanded = not (classic or money_shortlist or original_plans)
        self.chained_draw = self.expanded and chained_draw
        self.adaptive = self.expanded and not fixed_refinement
        self.scoring = self.adaptive and self.chained_draw and scoring
        self.spare_buys = self.scoring and spare_buys
        self.novel_purchases = self.spare_buys and novel_purchases
        self.diverse_parents = self.spare_buys and diverse_parents and not self.novel_purchases
        # Near-tie retests extend the default three-parent refinement only.
        self.near_ties = self.diverse_parents and near_ties
        self.refinement = None
        self.playoff = None
        self.budget = None
        if search_games is not None:
            if not blind:
                raise ValueError("A fixed search budget requires --blind")
            if search_games % 2 or not 1000 <= search_games <= 1_000_000:
                raise ValueError(
                    "Use an even search budget from 1,000 to 1,000,000 games"
                )
            # Allocate whole seat pairs. Give the last stage the rounding remainder.
            total = search_games // 2
            # Big Money separates good plans from weak ones but is a poor
            # judge of races between two strong engines.
            shortlist, final = (16, 10) if self.blind_playoff else (24, 14)
            if self.use_rivals:
                shortlist, final = 18, 8
            self.budget = {
                stage: total * percent // 100
                for stage, percent in (
                    ("Screen", 18),
                    ("Refine", 36),
                    ("Rivals" if self.use_rivals else "Shortlist", shortlist),
                    ("Final", final),
                )
            }
            self.budget["Cross-play"] = total - sum(self.budget.values())
        self.history = []
        # Distinct run seeds give disjoint ranges for every stage, independent of
        # candidate count, worker scheduling and the number of RNG draws.
        self.base = run_seed_base(seed)

    def stage(self, name, matches, pairs):
        # Keep the original rounds on their replay seeds. The two new rounds
        # get separate ranges before the benchmark, control and validation.
        if name in _ADAPTIVE_ROUNDS:
            slot, percent = _ADAPTIVE_ROUNDS[name]
            if not self.blind_playoff:
                slot += 1
            if self.budget is not None:
                # Transfer pairs only for rounds we actually play. Skipped
                # rounds leave the entire remaining budget to the finalists.
                cost = sum(self.budget.values()) * percent // 100
                self.budget[name] = cost
                self.budget["Final"] -= cost // 3
                self.budget["Cross-play"] -= cost - cost // 3
        else:
            slot = sum(item["stage"] not in _ADAPTIVE_ROUNDS for item in self.history)
        first_seed = self.base + slot * 1_000_000
        extra = 0
        if self.budget is not None:
            pairs, extra = divmod(self.budget[name], len(matches))
            if pairs == 0:
                raise ValueError(f"Too few games to cover all matches in {name}")
        print(
            f"{name}: {len(matches)} matches, {2 * (len(matches) * pairs + extra)} games",
            flush=True,
        )
        scores = []
        # Same shuffles for every candidate, with at most one extra pair.
        for group, size in ((matches[:extra], pairs + 1), (matches[extra:], pairs)):
            if group:
                scores.extend(
                    play_matches(
                        self.battle,
                        [(a.player, b.player) for a, b in group],
                        first_seed=first_seed,
                        pairs=size,
                    )
                )
        self.history.append(
            dict(
                stage=name,
                first_seed=first_seed,
                matches=[
                    dict(
                        left=a.label, right=b.label,
                        left_idea=a.idea, right_idea=b.idea, **score.summary()
                    )
                    for (a, b), score in zip(matches, scores, strict=True)
                ],
            )
        )
        return scores

    def incumbent(self, name):
        if name:
            player = self.battle.strategy_loader.get_strategy(name)
            if player is None:
                raise ValueError(f"Unknown incumbent {name!r}")
            if not player.required_kingdom_cards.issubset(
                get_card(c).name for c in self.board.kingdom_cards
            ):
                raise ValueError(f"Missing required piles for {name!r}")
            return Candidate("reference", name, player)
        money = money_control(self.board)
        options = [
            Candidate("baseline", money.name, money),
            *library_players(self.board),
        ]
        if len(options) == 1:
            return options[0]
        scores = self.tournament(
            "Choose incumbent", options, self.pairs * 2, require_win_over_first=True
        )
        return options[max(range(len(scores)), key=scores.__getitem__)]

    def tournament(self, name, candidates, pairs, *, require_win_over_first=False):
        indices = list(combinations(range(len(candidates)), 2))
        results = self.stage(
            name, [(candidates[i], candidates[j]) for i, j in indices], pairs
        )
        # For library selection the first player is Big Money. A specialist
        # can win a round robin against other specialists while losing
        # badly to money. Require a direct edge in this screening match.
        eligible = {0} if require_win_over_first else set(range(len(candidates)))
        shares = [[] for _ in candidates]
        for (i, j), result in zip(indices, results, strict=True):
            if i == 0 and not result.capped and result.share < 0.5:
                eligible.add(j)
            shares[i].append(result.share)
            shares[j].append(result.opponent_share)
        return [fmean(row) if i in eligible else -1 for i, row in enumerate(shares)]

    def rank(self, name, candidates, reference, multiplier):
        matches = [(c, reference) for c in distinct(candidates, reference.player)]
        if not matches:
            raise ValueError("No distinct challenges available for this kingdom")
        scores = self.stage(name, matches, self.pairs * multiplier)
        ranked = sorted(
            zip(matches, scores, strict=True), key=lambda row: row[1].rank, reverse=True
        )
        return [(c, score) for (c, _), score in ranked]

    def select(self, reference):
        initial = opening_candidates(
            self.board, reference.player, self.rng, classic=self.classic,
            card_knowledge=self.card_knowledge,
        )
        screened = self.rank("Screen", initial, reference, 1)
        expanded = refinements(
            self.board,
            [c for c, _ in screened],
            self.rng,
            classic=self.classic,
            expanded=self.expanded,
            chained_draw=self.chained_draw,
        )
        ranked = self.rank("Refine", expanded, reference, 2)

        def adapt(parents):
            previous = [reference, *(c for c, _ in screened), *(c for c, _ in ranked)]
            if not self.diverse_parents and not self.novel_purchases:
                parents = parents[:2]
            extra, self.refinement = refine_finalists(
                self.board, parents, previous, self.stage, self.pairs, self.rng,
                scoring=self.scoring, spare_buys=self.spare_buys,
                novel_purchases=self.novel_purchases,
                near_ties=self.near_ties,
            )
            return extra

        # Automatic lookup can also end up with only the money baseline.
        # Keep named challenges focused on the requested player.
        if self.use_rivals or (reference.family == "baseline" and not self.classic):
            if len(ranked) == 1:
                # A singleton has no rivals. Spend the remaining budget on it.
                if self.budget is not None:
                    self.budget["Final"] += (
                        self.budget["Rivals"] + self.budget["Cross-play"]
                    )
                self.stage("Final", [(ranked[0][0], reference)], self.pairs * 8)
                return ranked[0][0]
            winner, self.playoff = select_with_rivals(
                ranked,
                reference,
                self.stage,
                self.pairs,
                adapt=adapt if self.adaptive else None,
                diverse=self.diverse_parents,
            )
            return winner
        survivors = diverse_leaders([c for c, _ in ranked], 10)
        count = 5 if self.blind_playoff else 3
        finalists = self.rank("Shortlist", survivors, reference, 6)[:count]
        field = [c for c, _ in finalists]
        if self.adaptive:
            complete = [(c, score.share) for c, score in finalists if not score.capped]
            parents = (refinement_parents(complete) if self.diverse_parents
                       else diverse_leaders([c for c, _ in complete], 2))
            if (extra := adapt(parents)) is not None:
                field.append(extra)
        final = self.rank("Final", field, reference, 12)
        if len(final) == 1:
            return final[0][0]
        # Keep the incumbent as the main objective for a direct challenge.
        # Blind search has only a baseline, so favor wins over other finalists.
        weight = 0.6 if self.blind_playoff else 0.2
        cross = self.tournament("Cross-play", [c for c, _ in final], self.pairs * 4)

        def objective(i):
            match = final[i][1]
            return (
                not match.capped,
                match.share >= 0.5,
                (1 - weight) * match.share + weight * cross[i],
            )

        return final[max(range(len(final)), key=objective)][0]


def run(
    board_path,
    output,
    *,
    incumbent=None,
    seed=1,
    pairs=12,
    validation_pairs=800,
    workers=4,
    blind=False,
    classic=False,
    card_knowledge=True,
    money_shortlist=False,
    original_plans=False,
    chained_draw=True,
    scoring=True,
    spare_buys=True,
    diverse_parents=True,
    novel_purchases=False,
    near_ties=True,
    fixed_refinement=False,
    search_games=None,
    sample="Manual",
):
    """Write a runnable challenger, full selection record and promotion decision."""
    if not 1 <= validation_pairs <= 1_000_000:
        raise ValueError("Use 1 to 1,000,000 validation pairs")
    if blind and incumbent:
        raise ValueError("Blind search does not accept a named opponent")
    board = load_board(board_path)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with StrategyBattle(board_config=board, workers=workers, log_frequency=0) as battle:
        if battle.record:
            (output / "replay.txt").write_text(battle.archive_path.name + "\n")
        search = Search(
            battle,
            seed,
            pairs,
            blind=blind,
            classic=classic,
            card_knowledge=card_knowledge,
            money_shortlist=money_shortlist,
            original_plans=original_plans,
            chained_draw=chained_draw,
            scoring=scoring,
            spare_buys=spare_buys,
            diverse_parents=diverse_parents,
            novel_purchases=novel_purchases,
            near_ties=near_ties,
            fixed_refinement=fixed_refinement,
            search_games=search_games,
        )
        if blind:
            money = money_control(board)
            reference = Candidate("reference", money.name, money)
        else:
            reference = search.incumbent(incumbent)
        print(f"Incumbent: {reference.player.name}", flush=True)
        winner = search.select(reference)
        player = deepcopy(winner.player)
        player.name = f"{Path(board_path).stem.replace('_', ' ').title()} Challenger"
        saved = save_strategy_as_python(
            player,
            output / "challenger.py",
            "Challenger",
            clean_for_publication=False,
            description=winner.label,
        )
        record = dict(
            board=str(board_path),
            setup=asdict(board),
            sample=sample if blind else "Manual",
            blind=blind,
            classic=classic,
            money_shortlist=money_shortlist,
            card_knowledge_version=KNOWLEDGE_VERSION if search.card_knowledge else None,
            expanded=search.expanded,
            chained_draw=search.chained_draw,
            scoring=search.scoring,
            spare_buys=search.spare_buys,
            diverse_parents=search.diverse_parents,
            novel_purchases=search.novel_purchases,
            near_ties=search.near_ties,
            adaptive=search.adaptive,
            refinement=search.refinement,
            playoff=search.playoff,
            seed=seed,
            pairs=pairs if search_games is None else None,
            search_budget=search_games,
            incumbent=reference.label,
            incumbent_name=reference.player.name,
            challenger=winner.label,
            winner_idea=winner.idea,
            family=winner.family,
            stages=search.history,
            search_games=sum(
                row["games"] for stage in search.history for row in stage["matches"]
            ),
            control_seed=search.base + 8_000_000,
            validation_seed=search.base + 9_000_000,
            validation_pairs=validation_pairs,
        )
        print(f"Locked: {winner.label}", flush=True)
        (output / "selection.json").write_text(json.dumps(record, indent=2) + "\n")
        (match,) = play_matches(
            battle,
            [(saved, reference.player)],
            first_seed=record["validation_seed"],
            pairs=validation_pairs,
        )
        summary = verdict(match)
        record["validation"] = summary
        improved = summary["status"] == "improved"
        # A direct counter can be a poor general recommendation. Check both
        # policies against the same simple opponent without reopening selection.
        control = money_control(board)
        if improved and genome_signature(reference.player) != genome_signature(control):
            print(f"Checking both players against {control.name}", flush=True)
            original, challenger = play_matches(
                battle,
                [(reference.player, control), (saved, control)],
                first_seed=record["control_seed"],
                pairs=validation_pairs,
            )
            check = compare_control(original, challenger)
            record["control"] = dict(opponent=control.name, **check)
            improved = check["status"] == "no clear regression"
            print(
                f"{control.name}: {original.share:.1%} to {challenger.share:.1%} "
                f"({check['status']})",
                flush=True,
            )
        record["promoted"] = improved
        selected = saved if improved else reference.player
        record["recommended"] = selected.name
        save_strategy_as_python(
            selected,
            output / "strategy.py",
            "Recommendation",
            clean_for_publication=False,
            description=selected.description,
        )
        record["targets"] = sorted(
            {r.card_name for r in selected.gain_priority}.intersection(board.kingdom_cards)
        )
        (output / "result.json").write_text(json.dumps(record, indent=2) + "\n")
        (output / "index.html").write_text(
            render_search_page(selected, board, record), encoding="utf-8"
        )
        low, high = summary["interval"]
        print(
            f"Direct match {summary['status']}: {match.share:.1%} ({low:.1%} to {high:.1%}) "
            f"against {reference.player.name}. Recommended: {selected.name}",
            flush=True,
        )
        collect(output / "index.html", board, record)
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument(
        "--incumbent",
        help="Registered strategy name. Default: run a library tournament.",
    )
    parser.add_argument(
        "--blind",
        action="store_true",
        help="Use the board and a money control only, with no library lookup",
    )
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument(
        "--classic",
        action="store_true",
        help="Replay the original challenger generator and ranking",
    )
    replay.add_argument(
        "--money-shortlist",
        action="store_true",
        help="Replay the earlier blind ranking with only Big Money before the finals",
    )
    replay.add_argument(
        "--original-plans",
        action="store_true",
        help="Use the earlier deck generator while keeping rival evaluation",
    )
    replay.add_argument(
        "--fixed-refinement",
        action="store_true",
        help="Replay the expanded generator without adapting to the finalists",
    )
    parser.add_argument(
        "--no-card-knowledge", action="store_false", dest="card_knowledge",
        help="Compare with the same search without the reusable card hypotheses",
    )
    # Can be combined with --fixed-refinement to replay earlier expanded searches.
    parser.add_argument(
        "--no-chained-draw",
        action="store_false",
        dest="chained_draw",
        help="Replay engine generation before combining helpers for action-neutral draw",
    )
    parser.add_argument(
        "--no-scoring-plans",
        action="store_false",
        dest="scoring",
        help="Replay refinement before testing extra purchases and Province upgrades",
    )
    parser.add_argument(
        "--no-spare-buys", action="store_false", dest="spare_buys",
        help="Replay refinement before trying cheap support after Silver",
    )
    parser.add_argument(
        "--strict-retests", action="store_false", dest="near_ties",
        help="Replay refinement that retests only outright winners",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--novel-purchases", action="store_true",
        help="Try a third rival finalist with new purchase targets and split trials 4/2/2",
    )
    selection.add_argument(
        "--two-parents", action="store_false", dest="diverse_parents",
        help="Replay the previous two-parent refinement and 5/3 trial split",
    )
    parser.add_argument(
        "--search-games",
        type=int,
        help="Fixed blind selection budget in games, overriding --pairs",
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--pairs", type=int, default=12, help="Seat pairs per opening match"
    )
    parser.add_argument("--validation-pairs", type=int, default=800)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    output = args.output_dir or Path("reports/search") / args.board.stem / (
        ("blind-" if args.blind else "")
        + ("classic-" if args.classic else "")
        + ("money-" if args.money_shortlist else "")
        + ("original-" if args.original_plans else "")
        + ("" if args.chained_draw else "previous-")
        + ("" if args.scoring else "no-scoring-")
        + ("" if args.spare_buys else "no-spare-")
        + ("novel-purchases-" if args.novel_purchases else "")
        + ("" if args.diverse_parents else "two-parents-")
        + ("" if args.near_ties else "strict-")
        + ("fixed-" if args.fixed_refinement else "")
        + ("" if args.card_knowledge else "no-knowledge-")
        + f"seed-{args.seed}"
    )
    run(
        args.board,
        output,
        incumbent=args.incumbent,
        seed=args.seed,
        pairs=args.pairs,
        validation_pairs=args.validation_pairs,
        workers=args.workers,
        blind=args.blind,
        classic=args.classic,
        card_knowledge=args.card_knowledge,
        money_shortlist=args.money_shortlist,
        original_plans=args.original_plans,
        chained_draw=args.chained_draw,
        scoring=args.scoring,
        spare_buys=args.spare_buys,
        diverse_parents=args.diverse_parents,
        novel_purchases=args.novel_purchases,
        near_ties=args.near_ties,
        fixed_refinement=args.fixed_refinement,
        search_games=args.search_games,
    )
    print(f"Results in {output}")


if __name__ == "__main__":
    main()
