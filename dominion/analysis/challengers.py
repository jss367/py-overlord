"""Build small, interpretable challenges to a board's incumbent player."""

from copy import deepcopy
from dataclasses import dataclass
from itertools import islice
import random

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.card_knowledge import knowledge_candidates
from dominion.analysis.deck_plans import DeckPlan, compile_plan, deck_plans, interaction_plans
from dominion.analysis.draw_plans import draw_plans
from dominion.analysis.engine_archetypes import build_engine_seeds
from dominion.analysis.engine_plans import compile_engine, engine_plans
from dominion.analysis.seed_genomes import build_seed_genomes
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.strategic_genome import StrategicGenome
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule
from dominion.strategy.seed_policy import mutate_parameters
from dominion.strategy.strategies.big_money import create_big_money_late_points


@dataclass
class Candidate:
    family: str
    label: str
    player: EnhancedStrategy
    focal: str | None = None
    plan: DeckPlan | None = None
    engine: StrategicGenome | None = None
    idea: str | None = None


def distinct(candidates, incumbent):
    """Keep the first description of each policy, excluding the control."""
    seen = {genome_signature(incumbent)}
    for candidate in candidates:
        key = genome_signature(candidate.player)
        if key not in seen:
            seen.add(key)
            yield candidate


def _kingdom(board, *, classic):
    return {
        name: cap
        for name, cap in kingdom_capabilities(
            board.kingdom_cards, classic=classic
        ).items()
        if name not in BASE_SUPPLY_CARDS
    }


def money_control(board, *, duchy=4, estate=2):
    """Keep the comparison meaningful when extra basic piles are present."""
    player = create_big_money_late_points()
    priority = []
    if "Colony" in board.kingdom_cards:
        priority.append(Rule("Colony"))
    if "Platinum" in board.kingdom_cards:
        priority.append(Rule("Platinum", Rule.max_in_deck("Platinum", 2)))
        player.treasure_priority.insert(0, Rule("Platinum"))
    if priority:
        player.name += " with " + " and ".join(r.card for r in priority)
        player.description = "Prioritize the extra basic piles before Province, taking at most two Platinums."
    player.gain_priority = [
        *priority,
        Rule("Province"),
        Rule("Duchy", Rule.provinces_left("<=", duchy)),
        Rule("Estate", Rule.provinces_left("<=", estate)),
        Rule("Gold"),
        Rule("Silver"),
    ]
    return player


def _money(board, card, copies, before_gold, *, support=None, duchy=4, estate=2):
    """Test whether adding a card is worth giving up Gold or only Silver."""
    player = money_control(board, duchy=duchy, estate=estate)
    targets = [Rule(card, Rule.max_in_deck(card, copies))]
    if support:
        targets.append(Rule(support, Rule.max_in_deck(support, 2)))
    insert_at = -2 if before_gold else -1  # Before Gold or before Silver.
    player.gain_priority[insert_at:insert_at] = targets
    # Play action providers first. Include kingdom Treasures in the play list.
    cards = [get_card(r.card) for r in targets]
    cards.sort(key=lambda c: -c.stats.actions)
    player.action_priority = [Rule(c.name) for c in cards if c.is_action]
    player.treasure_priority[:0] = [Rule(c.name) for c in cards if c.is_treasure]
    player.trash_priority = [
        Rule("Curse"),
        Rule("Estate", Rule.provinces_left(">", 2)),
        Rule("Copper", Rule.treasure_value_in_deck(">", 7)),
    ]
    if support:
        # Gainers can acquire support even when purchases favor the payload.
        player.free_gain_priority = [*reversed(targets), Rule("Gold"), Rule("Silver")]
    label = f"{copies} {card}" + (f" + 2 {support}" if support else "")
    label += (
        f" {'before' if before_gold else 'after'} Gold, Duchy {duchy}, Estate {estate}"
    )
    return Candidate("combination" if support else "money", label, player, card)


def _butcher_plans(board, cards, *, refine=False):
    """Use Gold twice, first for buying power and later as Province material."""
    if "Butcher" not in cards:
        return
    draws = sorted(
        (c for c in cards.values() if c.is_action and c.draw >= 2),
        key=lambda c: (-c.draw, c.cost, c.name),
    )
    # Try a draw card that spends an Action and one that replaces it.
    partners = [None]
    for terminal in (True, False):
        draw = next((c for c in draws if (c.actions == 0) == terminal), None)
        if draw:
            partners.append(draw)

    # Vary when to sacrifice Gold and when to start gaining Duchies together.
    timings = ((8, 4), (5, 3), (6, 5)) if refine else ((5, 4),)
    for draw in partners:
        for copies in (1, 2):
            for gold_at, duchy_at in timings:
                player = _money(board, "Butcher", copies, False).player
                label = f"{copies} Butcher after Gold"
                if draw:
                    cap = 3 if draw.actions else 1
                    player.gain_priority.insert(
                        -1, Rule(draw.name, Rule.max_in_deck(draw.name, cap))
                    )
                    player.action_priority.insert(
                        0 if draw.actions else 1, Rule(draw.name)
                    )
                    label += f" then {cap} {draw.name}"
                late = Rule.provinces_left("<=", duchy_at)
                # Use the upgrade when the hand falls short of a purchase.
                # With $8 available, keep both the Gold and the Province buy.
                short = Rule.projected_coins("<", 8)
                player.trash_priority = [
                    Rule("Gold", Rule.and_(Rule.provinces_left("<=", gold_at), short)),
                    Rule("Silver", Rule.and_(late, Rule.projected_coins("<", 5))),
                    Rule("Estate", Rule.and_(Rule.provinces_left(">", 2), short)),
                ]
                player.free_gain_priority = [
                    Rule("Province"), Rule("Duchy", late), Rule("Silver")
                ]
                label += f". Upgrade Gold at {gold_at} Provinces left, Silver at {duchy_at}."
                yield Candidate("Butcher upgrades", label, player)


def _gain_plans(board, incumbent, *, classic):
    """Separate free gains from buys when an extra gain can score immediately."""
    if type(incumbent).choose_free_gain is not EnhancedStrategy.choose_free_gain:
        return
    cards = _kingdom(board, classic=classic)
    victories = sorted(
        (name for name in cards if get_card(name).is_victory),
        key=lambda name: (cards[name].cost, name),
    )
    if not victories:
        return
    for order in (victories, list(reversed(victories))):
        for early_duchy in (True, False):
            player = deepcopy(incumbent)
            priority = [Rule(name) for name in order]
            priority.insert(0 if early_duchy else len(priority), Rule("Duchy"))
            player.free_gain_priority = [Rule("Province"), *priority, Rule("Estate")]
            label = "Free gains: " + ", ".join(
                r.card for r in player.free_gain_priority
            )
            yield Candidate("gain", label, player)
    for name, card in cards.items():
        if card.is_gainer:
            for copies in (2, 4, 10):
                player = deepcopy(incumbent)
                player.free_gain_priority = [
                    Rule(name, Rule.max_in_deck(name, copies)),
                    *(Rule(c) for c in victories),
                    Rule("Duchy"),
                    Rule("Estate"),
                ]
                yield Candidate("gain", f"Gain {copies} {name} before Victory", player)


def parameter_variants(parent, rng, count):
    """Rebuild the seed's live settings while retaining its free-gain experiment."""
    if not parent.player.parameter_limits:
        return
    params = parent.player.strategy_parameters()
    for i in range(count):
        child = mutate_parameters(parent.player, (0.08, 0.25, 0.45)[i % 3], rng)
        changes = ", ".join(
            f"{k}={v}" for k, v in child.strategy_parameters().items() if params[k] != v
        )
        yield Candidate("settings", f"{parent.label} / {changes}", child)


def plan_candidate(board, plan):
    return Candidate(plan.family, plan.label, compile_plan(board, plan), plan=plan)


def engine_candidate(board, family, focus, genome):
    player = compile_engine(board, family, focus, genome)
    return Candidate(family, player.description, player, focal=focus, engine=genome)


def opening_candidates(
    board: BoardConfig,
    incumbent: EnhancedStrategy,
    rng: random.Random,
    *,
    classic=False,
    card_knowledge=True,
):
    """Probe the kingdom directly, without looking up its benchmark's card list."""
    yield Candidate("money", "Late points", money_control(board))
    cards = _kingdom(board, classic=classic)
    for name, card in cards.items():
        if card.is_action or card.is_treasure:
            for copies, before in ((2, False), (2, True), (1, False)):
                yield _money(board, name, copies, before)
    for name, engine in build_engine_seeds(board, classic=classic):
        yield Candidate("engine", name, engine)
    for name, trick in build_seed_genomes(board):
        yield Candidate("interaction", name, trick)
    yield from _gain_plans(board, incumbent, classic=classic)
    yield from parameter_variants(Candidate("seed", incumbent.name, incumbent), rng, 16)
    if not classic:
        yield from _butcher_plans(board, cards)
        for plan in (*deck_plans(board), *interaction_plans(board)):
            yield plan_candidate(board, plan)
        if card_knowledge:
            for card, player in knowledge_candidates(board):
                yield Candidate("Card knowledge", player.description, player, focal=card, idea=player.knowledge_proposal)


def diverse_leaders(ranked, count):
    """Reserve a place for the top example of each family before filling by rank."""
    families = {}
    for c in ranked:
        families.setdefault(c.family, c)
    picked = list(families.values())[:count]
    picked_ids = {id(c) for c in picked}
    rest = (c for c in ranked if id(c) not in picked_ids)
    return picked + list(islice(rest, count - len(picked)))


def refinements(board, ranked, rng, *, classic=False, expanded=True, chained_draw=True):
    """Combine successful purchases, tune scoring and revisit live seed settings."""
    yield from diverse_leaders(ranked, 10)
    focal = {}
    for c in ranked:
        if c.focal:
            focal.setdefault(c.focal, c)
    cards = _kingdom(board, classic=classic)
    for card in list(focal)[:2]:
        for copies, before in ((1, True), (3, False), (3, True), (5, True)):
            yield _money(board, card, copies, before)
        for before in (False, True):
            for duchy, estate in ((3, 2), (4, 3), (5, 2)):
                yield _money(board, card, 2, before, duchy=duchy, estate=estate)
        for support, caps in cards.items():
            if support != card and (caps.is_action or caps.is_treasure):
                yield _money(board, card, 2, False, support=support)
    for parent in islice((c for c in ranked if c.player.parameter_limits), 2):
        yield from parameter_variants(parent, rng, 8)
    if not classic:
        # A short screen against money can miss a deck specialized in racing
        # other engines. Give each plan a second try, then vary family leaders.
        yield from _butcher_plans(board, cards, refine=True)
        plans = [c for c in ranked if c.plan is not None]
        yield from plans
        for parent in diverse_leaders(plans, 4):
            for variant in parent.plan.variants(rng):
                yield plan_candidate(board, variant)

        # Give complete, interdependent builds a trial even if none of the
        # individual cards reached the top of the opening screen.
        if expanded:
            for family, focus, genome in engine_plans(board):
                yield engine_candidate(board, family, focus, genome)
            if chained_draw:
                for focus, player in draw_plans(board, rng):
                    yield Candidate(player.name, player.description, player, focal=focus)
