"""Compose engines whose purchases depend on the deck built so far."""

from collections.abc import Iterator

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.deck_plans import reachable
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS
from dominion.boards.loader import BoardConfig
from dominion.simulation.strategic_genome import (
    BuildTarget,
    DeckTarget,
    EconomyPlan,
    GreeningPlan,
    OpeningTarget,
    StrategicGenome,
    TacticalPlan,
)
from dominion.simulation.structured_genome import KingdomInfo
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule


def _treasure_engines(cards, info, village, draw, discount):
    """Use gains for cheap components, saving buys for expensive payloads."""
    bank = next((c for c in cards if c.coins_per_treasure), None)
    multiplier = next((c for c in cards if c.is_multiplier), None)
    gainer = next(
        (
            c
            for c in cards
            if c.gain_limit
            and c not in (village, draw)
            and any(reachable(c, t, discount) for t in (village, draw))
        ),
        None,
    )
    buy = next((c for c in cards if c.actions and c.buys and c != village), None)
    if not (draw.draw_per_treasure or bank or info.has_colony):
        return
    # Pair larger draw targets with more gainers and a later scoring switch.
    for size, gainers, threshold in ((5, 1, 1), (7, 2, 2), (8, 2, 4)):
        core = [
            BuildTarget(draw.name, size, balance_card=village.name),
            BuildTarget(village.name, size),
        ]
        payload = []
        if bank:
            payload.append(BuildTarget(bank.name, 3))
        if multiplier:
            payload.append(
                BuildTarget(
                    multiplier.name, 2, requires_card=draw.name, requires_copies=2
                )
            )
        if buy:
            payload.append(BuildTarget(buy.name, 2))
        targets = [
            DeckTarget(c.name, size)
            for c in (draw, village)
            if gainer and reachable(gainer, c, discount)
        ]
        orders = (payload + core, core + payload) if payload else (core,)
        for targets_in_order in orders:
            genome = StrategicGenome(
                openings=[
                    OpeningTarget(
                        gainer.name, gainers, through_turn=5, only_first_gain=True
                    )
                ]
                if gainer
                else [],
                build_targets=targets_in_order,
                economy=EconomyPlan(silver_cap=2, gold_cap=1),
                greening=GreeningPlan(
                    colony_mode="multi_buy" if threshold > 1 else "always",
                    colony_min_copies=threshold,
                    colony_fallback_turn=18,
                    province_mode="colony_or_turn" if info.has_colony else "always",
                    province_from_turn=18,
                    duchy_threshold=3,
                ),
                action_order=[
                    c.name
                    for c in (village, buy, multiplier, draw, gainer)
                    if c and c.is_action
                ],
                treasure_order=([gainer.name] if gainer and gainer.is_treasure else [])
                + (["Platinum"] if info.has_platinum else [])
                + ["Gold", "Silver", "Copper"]
                + ([bank.name] if bank else []),
                tactics=TacticalPlan(
                    balanced_gain_source=gainer.name if gainer else None,
                    balanced_gain_targets=targets,
                    protected_multipliers=[multiplier.name] if multiplier else [],
                ),
            )
            yield "Treasure engine", draw.name, genome


def _action_engines(cards, village, draw):
    """Balance terminal draw with actions, then add a scoring or attack payload."""
    refill = next(
        (
            c
            for c in cards
            if c.is_action
            and c.draw >= 2
            and not c.actions
            and c != draw
            and not c.is_attack
        ),
        None,
    )
    points = next((c for c in cards if c.points_per_play), None)
    bonus = next(
        (c for c in cards if c.gain_cheaper_card and c.actions >= 2 and c != village),
        None,
    )
    trash = next((c for c in cards if c.is_trasher and c.actions and c != draw), None)
    # Favor repeatable points, then a disruptive terminal or a cantrip
    # that turns excess draw into money. A second draw card is optional.
    payload = points or next(
        (c for c in cards if c.is_attack and c != draw and c.coins >= 2), None
    )
    if not payload:
        payload = next(
            (c for c in cards if c.actions == 1 and c.coins and c.buys), None
        )
    if not payload and not draw.is_attack and not trash and not bonus:
        return
    for size in (3, 5):
        for helper in dict.fromkeys((None, trash, refill)):
            targets = []
            if bonus:
                targets.append(BuildTarget(bonus.name, 3))
            if helper and helper == trash:
                targets.append(BuildTarget(helper.name, 1))
            targets.append(BuildTarget(draw.name, size, balance_card=village.name))
            if helper and helper == refill:
                targets.append(BuildTarget(helper.name, 2, requires_card=draw.name))
            if payload:
                targets.append(
                    BuildTarget(
                        payload.name, 4 if points else 2, requires_card=draw.name
                    )
                )
            targets.append(BuildTarget(village.name, size + 2))
            order = [
                c.name
                for c in (
                    village,
                    bonus,
                    helper if helper == trash else None,
                    draw,
                    helper if helper == refill else None,
                    payload,
                )
                if c
            ]
            yield (
                "Balanced actions",
                draw.name,
                StrategicGenome(
                    build_targets=targets,
                    economy=EconomyPlan(silver_cap=2, gold_cap=2),
                    greening=GreeningPlan(estate_mode="threshold"),
                    action_order=order,
                    treasure_order=["Gold", "Silver", "Copper"],
                ),
            )


def _attack_engines(cards):
    """Use extra Actions or Villagers to play several attacks that draw cards."""
    village = next((c for c in cards if c.flexible_village), None)
    trash = next((c for c in cards if c.trash_for_villagers), None)
    starter = next((c for c in cards if c.gain_villager), None)
    treasure = next(
        (c for c in cards if c.is_treasure and c.buys and c.coins >= 2), None
    )
    if not (village or trash or starter):
        return
    attacks = [c for c in cards if c.is_attack and c.draw >= 2]
    for attack in attacks:
        other = next((c for c in attacks if c != attack), None)
        # An opening Villager alone supports fewer terminals. Try a
        # denser attack deck with a renewable source of Actions.
        variants = [(3 if village else 2, None)]
        if trash:
            variants.append((3, trash))
        elif village:
            variants.append((2, None))
        for copies, trasher in variants:
            for secondary in (None, other) if other else (None,):
                targets = []
                if trasher:
                    targets.append(BuildTarget(trasher.name, 1))
                targets.append(BuildTarget(attack.name, copies))
                if secondary:
                    targets.append(BuildTarget(secondary.name, 2))
                if treasure:
                    targets.append(BuildTarget(treasure.name, 2))
                if starter:
                    targets.append(BuildTarget(starter.name, 2))
                if village:
                    targets.append(BuildTarget(village.name, 5))
                order = [
                    c.name for c in (village, trasher, attack, secondary, starter) if c
                ]
                yield (
                    "Chained attacks",
                    attack.name,
                    StrategicGenome(
                        openings=[OpeningTarget(starter.name, 1, 2)] if starter else [],
                        build_targets=targets,
                        action_order=order,
                        treasure_order=([treasure.name] if treasure else [])
                        + ["Gold", "Silver", "Copper"],
                        card_decision_policies={"squire": {"support_actions": True}}
                        if village
                        else None,
                        greening=GreeningPlan(estate_mode="threshold"),
                        economy=EconomyPlan(silver_cap=2),
                    ),
                )


def _discount_engines(cards, village):
    """Line up price reductions, extra buys and draw in the same turn."""
    discount = next((c for c in cards if c.discounts), None)
    if not discount or (not discount.actions and not village):
        return
    buys = (
        discount
        if discount.buys
        else max(
            (c for c in cards if c.buys and c != village),
            key=lambda c: (c.actions, c.draw, c.coins),
            default=None,
        )
    )
    draw = max(
        (
            c
            for c in cards
            if c.is_action and c.draw >= 2 and c != village and (c.actions or village)
        ),
        key=lambda c: (c.actions, c.draw),
        default=None,
    )
    if not buys or not draw:
        return
    for size in (3, 5):
        targets = [
            BuildTarget(
                draw.name,
                size,
                balance_card=village.name if village and not draw.actions else None,
            ),
            BuildTarget(discount.name, size, balance_card=draw.name),
        ]
        if buys not in (draw, discount):
            targets.append(BuildTarget(buys.name, 2, requires_card=draw.name))
        if village:
            targets.append(
                BuildTarget(
                    village.name,
                    size if not draw.actions else 2,
                    balance_card=draw.name,
                )
            )
        order = list(
            dict.fromkeys(
                c.name for c in (village, draw, discount, buys) if c and c.is_action
            )
        )
        treasures = [buys.name] if buys.is_treasure else []
        yield (
            "Stack discounts",
            discount.name,
            StrategicGenome(
                build_targets=targets,
                action_order=order,
                treasure_order=treasures + ["Gold", "Silver", "Copper"],
                greening=GreeningPlan(estate_mode="threshold"),
                economy=EconomyPlan(silver_cap=3),
            ),
        )


def _engine_plans(caps, info, discount) -> Iterator[tuple[str, str, StrategicGenome]]:
    cards = sorted(
        (c for c in caps.values() if c.name not in BASE_SUPPLY_CARDS),
        key=lambda c: (c.cost, c.name),
    )
    village = next((c for c in cards if c.is_action and c.actions >= 2), None)
    draw = max(
        (c for c in cards if c.is_action and not c.actions and c.draw >= 2),
        key=lambda c: (c.draw_per_treasure, c.draw, c.is_attack, c.buys),
        default=None,
    )
    if village and draw:
        yield from _treasure_engines(cards, info, village, draw, discount)
        if not info.has_colony:
            yield from _action_engines(cards, village, draw)
    if not info.has_colony:
        yield from _attack_engines(cards)
        yield from _discount_engines(cards, village)


def engine_plans(board: BoardConfig) -> Iterator[tuple[str, str, StrategicGenome]]:
    caps = kingdom_capabilities(board.kingdom_cards)
    info = KingdomInfo.from_kingdom(list(caps))
    yield from _engine_plans(caps, info, board.card_cost_reduction)


def compile_engine(board, family, focus, genome) -> EnhancedStrategy:
    """Apply the same tactical rules to the initial engine and its descendants."""
    caps = kingdom_capabilities(board.kingdom_cards)
    info = KingdomInfo.from_kingdom(list(caps))
    player = genome.compile_into(EnhancedStrategy(), info)
    # Below we specialize the compiled rules. Keep the rules authoritative
    # so a later edit cannot silently restore an earlier genome.
    del player._strategic_genome
    if genome.card_decision_policies and "squire" in genome.card_decision_policies:
        player.trash_priority.insert(0, Rule("Squire"))
        for card in genome.action_order:
            if caps[card].trash_for_villagers:
                player.action_priority.insert(
                    0, Rule(card, Rule.card_in_hand("Squire"))
                )
    if caps[focus].discounts:
        province = next(
            rule for rule in player.gain_priority if rule.card == "Province"
        )
        province.condition = Rule.or_(
            Rule.provinces_left("<=", 4), Rule.multi_buy_greening("Province", 2, 15)
        )
    opening = ", ".join(f"{t.copies} {t.card}" for t in genome.openings)
    targets = ", ".join(f"{t.copies} {t.card}" for t in genome.build_targets)
    label = (
        f"{family}. "
        + (f"Open with {opening}. " if opening else "")
        + f"Build {targets}."
    )
    if info.has_colony and genome.greening.colony_mode == "multi_buy":
        label += f" Aim for {genome.greening.colony_min_copies} Colonies in one turn."
    player.name = family
    player.description = label
    return player


def compiled_engines(board: BoardConfig) -> Iterator[tuple[str, str, EnhancedStrategy]]:
    """Compile complete portable policies, retaining distinct scoring choices."""
    for family, focus, genome in engine_plans(board):
        yield family, focus, compile_engine(board, family, focus, genome)
