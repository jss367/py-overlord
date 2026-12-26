"""Test promising decks against rivals discovered on the same board."""

from itertools import combinations
from statistics import fmean

from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.simulation.adversarial_league import aggregate_fitness


def _approach(candidate):
    """Small cap changes should not crowd out a different way to score."""
    if plan := candidate.plan:
        return (
            candidate.family,
            tuple(name for name, _ in plan.build),
            tuple(name for name, _ in plan.gains),
        )
    return candidate.family, candidate.focal


def contenders(ranked, limit=14):
    """Keep the top five, then prioritize new approaches before filling by rank."""
    first = {}
    for i, (candidate, _) in enumerate(ranked):
        first.setdefault(_approach(candidate), i)
    leaders = set(first.values())
    order = sorted(
        range(len(ranked)),
        key=lambda i: (bool(ranked[i][1].capped), i >= 5, i not in leaders, i),
    )
    # Restore rank order so that the strongest different rival comes first.
    return [ranked[i] for i in sorted(order[:limit])]


def _play(candidates, indices, stage, name, pairs):
    """One seat-balanced match supplies both directions. Capped games score zero."""
    results = stage(name, [(candidates[i], candidates[j]) for i, j in indices], pairs)
    scores = [{i: 0.5} for i in range(len(candidates))]
    incomplete = set()
    for (i, j), result in zip(indices, results, strict=True):
        scores[i][j] = result.share
        scores[j][i] = result.opponent_share
        if result.capped:
            incomplete.update((i, j))
    return scores, incomplete


def _core(candidate):
    """Kingdom purchases and planned free gains, ignoring caps and green timing."""
    player = candidate.player
    return (
        frozenset(
            rule.card
            for attr in ("gain_priority", "free_gain_priority")
            for rule in getattr(player, attr, None) or ()
        )
        - BASE_SUPPLY_CARDS
        - {"Potion"}
    )


def refinement_parents(ranked):
    """Keep the leader. Among near ties prefer the least overlapping core."""
    remaining = []
    seen = set()
    for candidate, score in ranked:
        core = _core(candidate)
        key = core or _approach(candidate)
        if key not in seen:
            remaining.append((candidate, score, core))
            seen.add(key)

    chosen = []
    while remaining and len(chosen) < 3:
        # Compare with the best remaining score, never chain near ties.
        threshold = remaining[0][1] - 0.02

        def novelty(index):
            core = remaining[index][2]
            return min(
                (len(core ^ other) / len(core | other) if core and other else 0.0)
                for _, _, other in chosen
            )

        eligible = [
            i for i, (_, score, _) in enumerate(remaining) if score >= threshold
        ]
        # max keeps the higher-ranked candidate when distances tie.
        index = max(eligible, key=novelty) if chosen else 0
        chosen.append(remaining.pop(index))
    return [candidate for candidate, _, _ in chosen]


def _qualify(ranked, stage, pairs, *, diverse=True):
    slate = contenders(ranked)
    candidates = [c for c, _ in slate]
    first = _approach(candidates[0])
    second = next((i for i, c in enumerate(candidates) if _approach(c) != first), 1)
    rivals = (0, second)
    indices = [
        (i, j)
        for i, j in combinations(range(len(slate)), 2)
        if i in rivals or j in rivals
    ]
    scores, incomplete = _play(candidates, indices, stage, "Rivals", pairs)
    # Use the existing money result as a third opponent. A rival gets the
    # neutral mirror score against itself, without spending any games.
    averages = [
        fmean([match.share, *(scores[i][j] for j in rivals)])
        for i, (_, match) in enumerate(slate)
    ]
    complete = [
        i not in incomplete and not match.capped for i, (_, match) in enumerate(slate)
    ]
    order = sorted(
        range(len(slate)), key=lambda i: (complete[i], averages[i]), reverse=True
    )
    # Give the money leader and its best counter a chance to settle their
    # matchup on fresh seeds, even when the other rival favors different decks.
    counters = [i for i in order if complete[i] and scores[i][0] > 0.5]
    reserved = [0] if complete[0] else []
    if counters:
        reserved.append(max(counters, key=lambda i: scores[i][0]))
    finalists = list(dict.fromkeys(reserved + order))[:5]
    report = dict(
        rivals=[candidates[i].label for i in rivals],
        contenders=[
            dict(
                label=candidates[i].label,
                money=slate[i][1].share,
                against_rivals=[scores[i][j] for j in rivals],
                mean=averages[i],
                complete=complete[i],
                advanced=i in finalists,
            )
            for i in order
        ],
    )
    if diverse:
        parents = refinement_parents(
            (candidates[i], averages[i])
            for i in order
            if complete[i] and i in finalists
        )
        return [candidates[i] for i in finalists], report, parents
    parents = {}
    for i in order:
        if complete[i] and i in finalists:
            parents.setdefault(_approach(candidates[i]), candidates[i])
    return [candidates[i] for i in finalists], report, list(parents.values())


def select_with_rivals(ranked, reference, stage, pairs, *, adapt=None, diverse=True):
    """Play all finalists against money and each other on two fresh panels."""
    finalists, report, parents = _qualify(ranked, stage, pairs * 2, diverse=diverse)
    if adapt and (extra := adapt(parents)) is not None:
        finalists.append(extra)
    money = stage("Final", [(c, reference) for c in finalists], pairs * 8)
    indices = list(combinations(range(len(finalists)), 2))
    scores, incomplete = _play(finalists, indices, stage, "Cross-play", pairs * 8)
    standings = []
    for i, (candidate, control) in enumerate(zip(finalists, money, strict=True)):
        opponents = [(reference.label, control.share)] + [
            (other.label, scores[i][j]) for j, other in enumerate(finalists) if i != j
        ]
        opponents.sort(key=lambda item: item[1])
        shares = [share for _, share in opponents]
        # Half overall performance and half performance against the hardest
        # two. This limits the reward for repeatedly beating easy opponents.
        score = aggregate_fitness(
            shares, worst_case_weight=0.5, worst_fraction=2 / len(shares)
        )
        standings.append(
            dict(
                label=candidate.label,
                complete=i not in incomplete and not control.capped,
                money=control.share,
                mean=fmean(shares),
                score=score,
                opponents=[
                    dict(label=label, share=share) for label, share in opponents
                ],
            )
        )
    order = sorted(
        range(len(finalists)),
        key=lambda i: (
            standings[i]["complete"],
            money[i].share >= 0.5,
            standings[i]["score"],
            standings[i]["mean"],
            money[i].share,
        ),
        reverse=True,
    )
    report["standings"] = [standings[i] for i in order]
    return finalists[order[0]], report
