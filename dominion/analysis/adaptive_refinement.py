"""Try local changes to strong decks, then develop the most promising branch."""

from copy import deepcopy
from dataclasses import replace
from itertools import chain, islice

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.challengers import (
    engine_candidate,
    plan_candidate,
    parameter_variants,
)
from dominion.analysis.scoring_plans import scoring_plans
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.cards.registry import get_card
from dominion.simulation.adversarial_league import genome_signature
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule
from dominion.strategy.strategies.big_money import BigMoneyStrategy


def _engine_variants(parent):
    """Preserve dependencies between purchases, gains and play order."""
    genome = parent.engine
    # Shift the draw/action balance together. On an attack deck the focus is
    # the main attack, so change its density without losing its support.
    core = {parent.focal}
    for target in genome.build_targets:
        if target.balance_card:
            core.update((target.card, target.balance_card))
    for delta in (-1, 1):
        child = deepcopy(genome)
        for target in child.build_targets:
            if target.card in core:
                target.copies = max(1, target.copies + delta)
        limits = {target.card: target.copies for target in child.build_targets}
        for target in child.tactics.balanced_gain_targets:
            target.copies = limits[target.card]
        yield child

    # Test buying the key card first even when the regular order favors
    # an expensive component. Opening and dependency checks still apply.
    child = deepcopy(genome)
    child.build_targets.sort(key=lambda target: target.card != parent.focal)
    yield child

    if genome.greening.province_mode == "colony_or_turn":
        for copies in (3, 2, 4, 1):
            child = deepcopy(genome)
            child.greening.colony_min_copies = copies
            child.greening.colony_mode = "always" if copies == 1 else "multi_buy"
            yield child

    for silver, duchy in ((4, 3), (1, 5)):
        child = deepcopy(genome)
        child.economy.silver_cap = silver
        child.greening.duchy_threshold = duchy
        yield child


def _support_variants(board, parent, *, spare=False):
    """Add a complementary pile to a money, interaction or simple engine deck."""
    cards = kingdom_capabilities(board.kingdom_cards)
    owned = {r.card for r in parent.player.gain_priority}
    # Keep intentionally gain-only finishers out of the opening buy order.
    policies = parent.player.card_decision_policies or {}
    for rule in parent.player.free_gain_priority or ():
        if rule.card in cards and cards[rule.card].province_upgrade in policies:
            owned.add(rule.card)
    options = [
        c
        for c in cards.values()
        if c.name not in owned
        and c.name not in BASE_SUPPLY_CARDS
        and (c.is_action or c.is_treasure)
    ]
    if spare:
        # An extra Buy often leaves less than Silver's price. Preserve the
        # parent's opening and payload instead of forcing a cheap card first.
        if "Silver" not in owned or not any(
            c.buys for c in cards.values() if c.name in owned
        ):
            return
        options = [
            c
            for c in options
            if c.cost < 3 and get_card(c.name).cost.comparison_tuple()[1:] == (0, 0)
        ]
    options.sort(
        key=lambda c: (
            not c.is_trasher,
            not c.is_attack,
            -c.actions,
            -c.draw,
            c.cost,
            c.name,
        )
    )
    for card in options:
        player = deepcopy(parent.player)
        copies = 1 if card.is_trasher or not card.actions else 2
        if spare and not card.is_trasher and (card.actions or card.draws_per_victory):
            copies = 3
        target = Rule(card.name, Rule.max_in_deck(card.name, copies))
        if spare:
            index = (
                next(
                    i for i, r in enumerate(player.gain_priority) if r.card == "Silver"
                )
                + 1
            )
        else:
            index = next(
                (
                    i
                    for i, r in enumerate(player.gain_priority)
                    if r.card in (parent.focal, "Gold", "Silver")
                ),
                len(player.gain_priority),
            )
        player.gain_priority.insert(index, target)
        if card.is_action:
            if spare and card.draws_per_victory:
                # Draw with cantrips before revealing, then play terminals.
                actions = player.action_priority
                position = next(
                    (
                        i
                        for i, r in enumerate(actions)
                        if r.card in cards and not cards[r.card].actions
                    ),
                    len(actions),
                )
                actions.insert(position, Rule(card.name))
            elif card.actions or card.is_trasher:
                player.action_priority.insert(0, Rule(card.name))
            else:
                player.action_priority.append(Rule(card.name))
        if card.is_treasure:
            player.treasure_priority.append(Rule(card.name))
        placement = " after Silver" if spare else ""
        label = (
            f"{parent.label.rstrip('.')}. Add up to {copies} {card.name}{placement}."
        )
        player.description = label
        yield replace(parent, label=label, player=player)


def variants(board, parent, rng):
    """Rebuild from the parent's representation, retaining its other decisions."""
    if parent.engine is not None:
        for genome in _engine_variants(parent):
            child = engine_candidate(board, parent.family, parent.focal, genome)
            child.label += (
                f" Take up to {genome.economy.silver_cap} Silver and buy Duchy"
                f" at {genome.greening.duchy_threshold} Provinces left."
            )
            child.player.description = child.label
            yield child
    elif plan := parent.plan:
        for variant in plan.variants(rng):
            yield plan_candidate(board, variant)
        if plan.family != "Pile rush":
            yield plan_candidate(board, replace(plan, gold_first=not plan.gold_first))
            for shift in (-2, 2):
                yield plan_candidate(
                    board, replace(plan, score_turn=max(1, plan.score_turn + shift))
                )
        elif plan.gains:
            for copies in (1, 3, 6):
                gains = tuple((name, copies if n else 0) for name, n in plan.gains)
                yield plan_candidate(board, replace(plan, gains=gains))
    elif parent.player.parameter_limits:
        yield from parameter_variants(parent, rng, 9)
    elif type(parent.player) in (EnhancedStrategy, BigMoneyStrategy):
        yield from _support_variants(board, parent)


def purchase_parents(parents):
    """Keep the two leaders and look for a different purchase plan among finalists."""
    selected = list(parents[:2])
    if len(parents) <= 2:
        return selected

    def targets(candidate):
        rules = candidate.player.gain_priority
        return {r.card for r in rules} - BASE_SUPPLY_CARDS - {"Potion"}

    used = set().union(*(targets(p) for p in selected))

    def novelty(candidate):
        cards = targets(candidate)
        return len(cards - used) / max(1, len(cards))

    # max preserves the ranking on ties. Do not spend a slot on a subset.
    third = max(parents[2:], key=novelty)
    if novelty(third):
        selected.append(third)
    return selected


def refine_finalists(
    board,
    parents,
    previous,
    stage,
    pairs,
    rng,
    *,
    scoring=True,
    spare_buys=True,
    novel_purchases=False,
    near_ties=True,
):
    """Let one new deck earn an extra seat. Never displace an original finalist."""
    seen = {genome_signature(c.player) for c in previous}

    def fresh(parent, *, initial=False):
        trials = scoring_plans(board, parent) if scoring and initial else ()
        spare = ()
        if (
            spare_buys
            and initial
            and parent.focal
            and not parent.engine
            and not parent.plan
            and type(parent.player) in (EnhancedStrategy, BigMoneyStrategy)
        ):
            spare = islice(_support_variants(board, parent, spare=True), 2)
        for child in chain(trials, spare, variants(board, parent, rng)):
            key = genome_signature(child.player)
            if key not in seen:
                seen.add(key)
                yield child

    # Preserve the two-parent split when a third distinct deck is unavailable.
    if novel_purchases:
        parents = purchase_parents(parents)
    streams = [(parent, fresh(parent, initial=True)) for parent in parents[:3]]
    quotas = (5, 3)
    if len(streams) == 3:
        quotas = (4, 2, 2) if novel_purchases else (3, 3, 2)
    probes = []
    for (parent, stream), quota in zip(streams, quotas):
        probes.extend((child, parent) for child in islice(stream, quota))
    for parent, stream in streams:
        probes.extend((child, parent) for child in islice(stream, 8 - len(probes)))
    if not probes:
        return None, None

    def ranked(name, matches):
        scores = stage(name, matches, pairs)
        ordered = sorted(
            zip(matches, scores, strict=True), key=lambda row: row[1].rank, reverse=True
        )
        return [(match, score.share) for match, score in ordered if not score.capped]

    report = dict(parents=[p.label for p, _ in streams], descendants=[], advanced=None)
    results = ranked("Explore", probes)
    leaders = [match for match, share in results if share > 0.5][:2]
    has_winner = bool(leaders)
    if near_ties and len(leaders) < 2:
        for match, share in results:
            if 0.48 <= share <= 0.5:
                report["near_tie"] = match[0].label
                leaders.append(match)
                break
    if not leaders:
        return None, report

    # Repeat the leading challenges on fresh seeds. Let the best child spawn
    # further edits, measured against its original parent for comparability.
    leader, root = leaders[0]
    report["leader"] = leader.label
    followups = []
    # A near-tie alone earns a rematch, without spawning untested descendants.
    if has_winner:
        followups = [(child, root) for child in islice(fresh(leader), 2)]
    report["descendants"] = [child.label for child, _ in followups]
    promoted = ranked("Develop", leaders + followups)
    if not promoted or promoted[0][1] <= 0.5:
        return None, report
    (child, parent), _ = promoted[0]
    report.update(advanced=child.label, parent=parent.label)
    return child, report
