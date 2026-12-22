"""Ordered card priorities, reusable conditions, and strategy decision hooks."""

from dataclasses import dataclass
from typing import Callable, Iterable, Optional, ClassVar

from dominion.cards.base_card import Card
from dominion.ai import tactical_defaults
from dominion.ai.gain_context import FreeGainContext
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState


class StrategyDecisionError(RuntimeError):
    """A strategy condition or decision observer failed during evaluation."""


def _rule_matches_card(rule_card: str, card: Card) -> bool:
    """Whether a priority rule written for ``rule_card`` applies to ``card``.

    The Knights pile is bought and played as individual Knights ("Sir
    Bailey", "Dame Anna", ...), so a rule for ``"Knights"`` matches any of
    them (the top of the pile when buying, whichever Knight is in hand when
    playing).
    """
    if card.name == rule_card:
        return True
    return rule_card == "Knights" and getattr(card, "is_knight", False)


def _rules_cover_card(rules: Iterable["PriorityRule"], card: Card) -> bool:
    """Whether any rule in ``rules`` is written for ``card`` (alias-aware).

    A card covered by a rule whose condition failed is a deliberate "no",
    not an unexpected card for the fallbacks to play or rank.
    """
    return any(_rule_matches_card(rule.card, card) for rule in rules)


@dataclass
class PriorityRule:
    """A card preference with an optional callable condition.

    Built-in condition factories attach a source expression for reporting and
    strategy export; execution always calls the condition itself.
    """

    card: str
    # Condition is an optional callable that receives (state, player) and returns a bool.
    condition: Optional[Callable[[GameState, PlayerState], bool]] = None

    @property
    def card_name(self) -> str:
        return self.card

    # Helper constructors -------------------------------------------------
    import operator as _op

    _OP_MAP: ClassVar[dict[str, Callable[[int, int], bool]]] = {
        "<": _op.lt,
        "<=": _op.le,
        ">": _op.gt,
        ">=": _op.ge,
        "==": _op.eq,
        "!=": _op.ne,
    }

    @staticmethod
    def _tag_source(fn: Callable, source: str) -> Callable:
        """Attach a ``_source`` attribute so the lambda can be serialized back to Python."""
        fn._source = source  # type: ignore[attr-defined]
        return fn

    @staticmethod
    def provinces_left(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda s, _me, _amount=amount, _cmp=cmp: _cmp(s.supply.get("Province", 0), _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.provinces_left({op!r}, {amount!r})")

    @staticmethod
    def colonies_left(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda s, _me, _amount=amount, _cmp=cmp: "Colony" in s.supply and _cmp(
            s.supply.get("Colony", 0), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.colonies_left({op!r}, {amount!r})")

    @staticmethod
    def can_buy_copies(card: str, copies: int):
        """Check live prices, Coffers, available Buys and remaining copies."""
        def condition(state, player):
            from dominion.cards.registry import get_card

            if player.buys < copies or state.supply.get(card, 0) < copies:
                return False
            price = state.get_card_cost(player, get_card(card))
            return player.coins + player.coin_tokens >= price * copies

        return PriorityRule._tag_source(condition, f"PriorityRule.can_buy_copies({card!r}, {copies!r})")

    @staticmethod
    def multi_buy_greening(card: str, copies: int, fallback_turn: int):
        """Commit after the first scoring card, or when a multi-buy is affordable."""
        def condition(state, player):
            from dominion.cards.registry import get_card

            if player.count_in_deck(card) > 0 or state.turn_number >= fallback_turn:
                return True
            cost = state.get_card_cost(player, get_card(card))
            return player.buys >= copies and player.coins >= copies * cost

        return PriorityRule._tag_source(
            condition, f"PriorityRule.multi_buy_greening({card!r}, {copies!r}, {fallback_turn!r})"
        )

    @staticmethod
    def reserve_treasure_for_gains(gainer: str, targets: list[tuple[str, int]]):
        """Play this Treasure unless an in-play gainer still needs a discard."""
        targets = list(targets)

        def condition(state, player):
            if not any(card.name == gainer for card in player.in_play):
                return True
            return not any(player.count_in_deck(card) < copies and state.supply.get(card, 0) > 0
                           for card, copies in targets)

        return PriorityRule._tag_source(
            condition, f"PriorityRule.reserve_treasure_for_gains({gainer!r}, {targets!r})"
        )

    @staticmethod
    def turn_number(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda s, _me, _amount=amount, _cmp=cmp: _cmp(s.turn_number, _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.turn_number({op!r}, {amount!r})")

    @staticmethod
    def resources(res: str, op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        cmp = PriorityRule._OP_MAP[op]

        def _get(me, res_name: str):
            if res_name == "hand_size":
                return len(me.hand)
            return getattr(me, res_name)

        fn = lambda s, me, _amount=amount, _cmp=cmp, _res=res: _cmp(_get(me, _res), _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.resources({res!r}, {op!r}, {amount!r})")

    @staticmethod
    def has_cards(cards: Iterable[str], amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the player has at least ``amount`` matching cards.

        ``amount=0`` is treated as "has none" rather than the mathematically
        tautological "has at least zero". Older evolved strategies commonly
        used ``has_cards(["X"], 0)`` to mean "do not have X yet"; preserving
        that intent avoids always-true rules that look strategic but fire
        unconditionally.
        """
        card_list = list(cards)
        if amount <= 0:
            fn = lambda _s, me, _cards=card_list: sum(me.count_in_deck(c) for c in _cards) == 0
        else:
            fn = lambda _s, me, _amount=amount, _cards=card_list: sum(me.count_in_deck(c) for c in _cards) >= _amount
        return PriorityRule._tag_source(fn, f"PriorityRule.has_cards({card_list!r}, {amount!r})")

    @staticmethod
    def has_no_cards(cards: Iterable[str]) -> Callable[[GameState, PlayerState], bool]:
        """Explicit spelling for "none of these cards are in the deck"."""
        card_list = list(cards)
        fn = lambda _s, me, _cards=card_list: sum(me.count_in_deck(c) for c in _cards) == 0
        return PriorityRule._tag_source(fn, f"PriorityRule.has_no_cards({card_list!r})")

    @staticmethod
    def max_in_deck(card_name: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the player has strictly fewer than ``amount`` copies of ``card_name``."""
        fn = lambda _s, me, _amount=amount, _card=card_name: me.count_in_deck(_card) < _amount
        return PriorityRule._tag_source(fn, f"PriorityRule.max_in_deck({card_name!r}, {amount!r})")

    @staticmethod
    def actions_in_play(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of action cards in play satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(
            sum(1 for c in me.in_play if c.is_action), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.actions_in_play({op!r}, {amount!r})")

    @staticmethod
    def actions_gained_this_turn(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of actions gained this turn satisfies the comparison.

        Useful for Cauldron-style triggers ("when this is the Nth action gained
        while X is in play"). Reads ``player.actions_gained_this_turn``, which
        is reset to 0 at the start of each of the player's turns."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(me.actions_gained_this_turn, _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.actions_gained_this_turn({op!r}, {amount!r})")

    @staticmethod
    def cards_gained_this_turn(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of cards gained this turn satisfies the comparison.

        Reads ``player.cards_gained_this_turn``, which is reset to 0 at the start
        of each of the player's turns."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(me.cards_gained_this_turn, _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.cards_gained_this_turn({op!r}, {amount!r})")

    @staticmethod
    def card_in_play(card_name: str) -> Callable[[GameState, PlayerState], bool]:
        """True when the named card is currently in play."""
        fn = lambda _s, me, _card=card_name: any(c.name == _card for c in me.in_play)
        return PriorityRule._tag_source(fn, f"PriorityRule.card_in_play({card_name!r})")

    @staticmethod
    def card_in_hand(card_name: str) -> Callable[[GameState, PlayerState], bool]:
        """True when the named card is currently in hand.

        Useful for synergy rules such as "play Village only if a terminal is in
        hand", e.g. ``and_(card_in_hand("Smithy"), resources("actions", "<", 2))``.
        """
        fn = lambda _s, me, _card=card_name: any(c.name == _card for c in me.hand)
        return PriorityRule._tag_source(fn, f"PriorityRule.card_in_hand({card_name!r})")

    @staticmethod
    def actions_in_hand(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of action cards currently in hand satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(
            sum(1 for c in me.hand if c.is_action), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.actions_in_hand({op!r}, {amount!r})")

    @staticmethod
    def terminals_in_hand(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of terminal action cards in hand satisfies the comparison.

        A terminal is an action that grants no ``+Action`` (``stats.actions == 0``)."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(
            sum(1 for c in me.hand if c.is_action and c.stats.actions == 0), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.terminals_in_hand({op!r}, {amount!r})")

    @staticmethod
    def projected_coins(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """Estimate the buy using current coins, Coffers and printed Treasure income."""
        compare = PriorityRule._OP_MAP[op]

        def condition(_state, me):
            income = sum(c.stats.coins for c in me.hand if c.is_treasure)
            return compare(me.coins + me.coin_tokens + income, amount)

        return PriorityRule._tag_source(
            condition, f"PriorityRule.projected_coins({op!r}, {amount!r})"
        )

    @staticmethod
    def treasures_in_hand(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of treasure cards currently in hand satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(
            sum(1 for c in me.hand if c.is_treasure), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.treasures_in_hand({op!r}, {amount!r})")

    @staticmethod
    def excess_actions(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when remaining actions minus terminals waiting in hand satisfies the comparison.

        ``excess_actions(">=", 1)`` answers "do I have headroom to play another terminal?"
        ``excess_actions("<", 1)`` answers "would playing another terminal strand me?"
        """
        cmp = PriorityRule._OP_MAP[op]

        def _eval(_s, me, _amount=amount, _cmp=cmp):
            terminals = sum(1 for c in me.hand if c.is_action and c.stats.actions == 0)
            return _cmp(me.actions - terminals, _amount)

        return PriorityRule._tag_source(_eval, f"PriorityRule.excess_actions({op!r}, {amount!r})")

    @staticmethod
    def deck_count_diff(card_a: str, card_b: str, op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when (count of card_a in deck) minus (count of card_b in deck) satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _a=card_a, _b=card_b, _amount=amount, _cmp=cmp: _cmp(
            me.count_in_deck(_a) - me.count_in_deck(_b), _amount
        )
        return PriorityRule._tag_source(fn, f"PriorityRule.deck_count_diff({card_a!r}, {card_b!r}, {op!r}, {amount!r})")

    @staticmethod
    def deck_group_diff(
        group_a: Iterable[str], group_b: Iterable[str], op: str, amount: int
    ) -> Callable[[GameState, PlayerState], bool]:
        """True when (owned copies of any card in ``group_a``) minus (owned copies
        of any card in ``group_b``) satisfies the comparison.

        The many-card form of :meth:`deck_count_diff`; lets a village rule
        track every terminal in the deck ("buy Wandering Minstrel while
        terminals exceed villages by more than one")."""
        cmp = PriorityRule._OP_MAP[op]
        a_list, b_list = list(group_a), list(group_b)
        fn = lambda _s, me, _a=a_list, _b=b_list, _amount=amount, _cmp=cmp: _cmp(
            sum(me.count_in_deck(c) for c in _a) - sum(me.count_in_deck(c) for c in _b),
            _amount,
        )
        return PriorityRule._tag_source(
            fn, f"PriorityRule.deck_group_diff({a_list!r}, {b_list!r}, {op!r}, {amount!r})"
        )

    @staticmethod
    def empty_piles(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the number of emptied supply piles satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda s, _me, _amount=amount, _cmp=cmp: _cmp(s.empty_piles, _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.empty_piles({op!r}, {amount!r})")

    @staticmethod
    def pile_count(card_name: str, op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when a named Supply pile's remaining count matches ``op``.

        Unlike ``provinces_left`` this is usable for any pile, which makes
        explicit pile-control policies representable: for example, buy an
        Estate only when it is the final card in the third pile.
        """
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda s, _me, _card=card_name, _amount=amount, _cmp=cmp: (
            _card in s.supply and _cmp(s.supply[_card], _amount)
        )
        return PriorityRule._tag_source(
            fn,
            f"PriorityRule.pile_count({card_name!r}, {op!r}, {amount!r})",
        )

    @staticmethod
    def uncontested_piles(cards: Iterable[str]) -> Callable[[GameState, PlayerState], bool]:
        """Check whether we can account for all missing copies in our own deck.

        This is a public signal for competition. Trashed or set-aside cards
        can also make a pile look contested.
        """
        from dominion.cards.registry import get_card

        names = list(cards)

        def _eval(state, me):
            return all(
                name in state.supply
                and state.supply[name] + me.count_in_deck(name) >= get_card(name).starting_supply(state)
                for name in names
            )

        return PriorityRule._tag_source(_eval, f"PriorityRule.uncontested_piles({names!r})")

    @staticmethod
    def deck_size(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the player's total deck size (all zones) satisfies the comparison."""
        cmp = PriorityRule._OP_MAP[op]
        fn = lambda _s, me, _amount=amount, _cmp=cmp: _cmp(len(me.all_cards()), _amount)
        return PriorityRule._tag_source(fn, f"PriorityRule.deck_size({op!r}, {amount!r})")

    @staticmethod
    def treasure_value_in_deck(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the printed coin value of all Treasures the player owns satisfies the comparison.

        Lets trashing rules keep an economy floor ("trash Copper while the deck
        still holds more than $6 of Treasure") instead of counting cards.
        """
        cmp = PriorityRule._OP_MAP[op]

        def _eval(_s, me, _amount=amount, _cmp=cmp):
            value = sum(c.stats.coins for c in me.all_cards() if c.is_treasure)
            return _cmp(value, _amount)

        return PriorityRule._tag_source(_eval, f"PriorityRule.treasure_value_in_deck({op!r}, {amount!r})")

    @staticmethod
    def action_density(op: str, percent: int) -> Callable[[GameState, PlayerState], bool]:
        """True when the percentage of action cards in the deck satisfies the comparison.
        Empty decks are treated as 0% density."""
        cmp = PriorityRule._OP_MAP[op]

        def _eval(_s, me, _amount=percent, _cmp=cmp):
            cards = me.all_cards()
            if not cards:
                return _cmp(0, _amount)
            density = sum(1 for c in cards if c.is_action) * 100 // len(cards)
            return _cmp(density, _amount)

        return PriorityRule._tag_source(_eval, f"PriorityRule.action_density({op!r}, {percent!r})")

    @staticmethod
    def score_diff(op: str, amount: int) -> Callable[[GameState, PlayerState], bool]:
        """True when (my VP - max opponent VP) satisfies the comparison.
        Useful for endgame decisions (e.g. trigger pile-out when ahead)."""
        cmp = PriorityRule._OP_MAP[op]

        def _eval(s, me, _amount=amount, _cmp=cmp):
            my_vp = me.get_victory_points(s)
            opp_vps = [
                p.get_victory_points(s) for p in s.players if p is not me
            ]
            opp_best = max(opp_vps) if opp_vps else 0
            return _cmp(my_vp - opp_best, _amount)

        return PriorityRule._tag_source(_eval, f"PriorityRule.score_diff({op!r}, {amount!r})")

    @staticmethod
    def always_true() -> Callable[[GameState, PlayerState], bool]:
        fn = lambda *_: True
        return PriorityRule._tag_source(fn, "PriorityRule.always_true()")

    # Logical combinators -------------------------------------------------
    @staticmethod
    def and_(*conds: Optional[Callable[[GameState, PlayerState], bool]]):
        conds = [c for c in conds if c is not None]

        if not conds:
            return PriorityRule.always_true()

        fn = lambda s, me: all(c(s, me) for c in conds)
        if not all(getattr(c, "_source", None) for c in conds):
            return fn
        sources = ", ".join(c._source for c in conds)
        return PriorityRule._tag_source(fn, f"PriorityRule.and_({sources})")

    @staticmethod
    def not_(cond: Callable[[GameState, PlayerState], bool]):
        fn = lambda s, me: not cond(s, me)
        if not getattr(cond, "_source", None):
            return fn
        return PriorityRule._tag_source(fn, f"PriorityRule.not_({cond._source})")

    @staticmethod
    def or_(*conds: Optional[Callable[[GameState, PlayerState], bool]]):
        conds = [c for c in conds if c is not None]

        if not conds:
            return PriorityRule.always_true()

        fn = lambda s, me: any(c(s, me) for c in conds)
        if not all(getattr(c, "_source", None) for c in conds):
            return fn
        sources = ", ".join(c._source for c in conds)
        return PriorityRule._tag_source(fn, f"PriorityRule.or_({sources})")


@dataclass
class WayRule:
    """A rule selecting a Way to use when playing a particular card.

    When the engine asks ``choose_way`` for ``card``, the strategy walks
    ``way_policy`` in order and picks the first rule whose ``card_name``
    matches the played card, whose ``condition`` (if any) passes, and whose
    ``way_name`` is in the list of available Ways for the kingdom.
    """

    card_name: str
    way_name: str
    condition: Optional[Callable[[GameState, PlayerState], bool]] = None


class EnhancedStrategy:
    """Base strategy container.

    It simply keeps ordered lists of :class:`PriorityRule` objects that the
    engine can later interpret.
    """

    # Mandatory dependencies for custom decisions, beyond ordinary card overlap.
    required_kingdom_cards: ClassVar[frozenset[str]] = frozenset()
    # Opt in when decisions read constructor settings instead of priority lists.
    # Values are inclusive upper limits. The lower limit is zero, and values
    # outside the interval (e.g. 99 for unlimited) are preserved.
    parameter_limits: ClassVar[dict[str, int]] = {}

    def strategy_parameters(self) -> dict:
        """Constructor arguments that control play, excluding per-game state.

        Parameterized seeds conventionally keep these in params. Override
        for required arguments or settings stored elsewhere.
        """
        return dict(getattr(self, "params", {}))

    def __init__(self) -> None:
        self.name: str = "Unnamed"
        self.description: str = ""
        self.version: str = "1.0"

        self.gain_priority: list[PriorityRule] = []
        # None inherits existing gain/phase preferences; [] opts into only tactics.
        self.free_gain_priority: list[PriorityRule] | None = None
        self.card_decision_policies: dict | None = None
        self.action_priority: list[PriorityRule] = []
        self.captain_target_priority: list[PriorityRule] = []
        self.band_of_misfits_target_priority: list[PriorityRule] = []
        self.trash_priority: list[PriorityRule] = []
        self.bounty_hunter_exile_priority: list[PriorityRule] = []
        self.treasure_priority: list[PriorityRule] = []
        self.way_policy: list[WayRule] = []
        # Landscapes the strategy is built around but never names in a rule.
        # A passive Landmark like Museum scores at game end and is never
        # gained, played or trashed, so listing it here is the only way the
        # board it needs travels with the strategy.
        self.landscapes: list[str] = []
        self._decision_trace_callback = None

    def choose_courtier_reveal(self, state, player, choices):
        from dominion.ai.tactical_defaults import courtier_reveal

        return courtier_reveal(state, player, choices)

    def should_gain_from_trash_with_rogue(self, state, player, choices):
        from dominion.ai.tactical_defaults import rogue_gain

        return rogue_gain(state, player, choices)

    def should_replay_treasure_with_counterfeit(self, state, player, choices):
        return tactical_defaults.counterfeit_treasure(state, player, choices)

    # ------------------------------------------------------------------
    def _eval_condition(self, rule, state, player, list_name):
        """Evaluate a priority condition with context and its original cause."""
        if rule.condition is None:
            return True
        try:
            return bool(rule.condition(state, player))
        except Exception as exc:
            raise StrategyDecisionError(
                f"Strategy {self.name!r}: {list_name} condition for "
                f"{rule.card!r} failed"
            ) from exc

    def _choose_from_priority(
        self,
        priority: list[PriorityRule],
        choices: list[Optional[Card]],
        state: GameState,
        player: PlayerState,
        list_name: str = "priority",
    ) -> Optional[Card]:
        """Return the first card whose rule condition evaluates to True.

        The rule condition is either ``None`` (always true) or a
        ``Callable[[GameState, PlayerState], bool]`` evaluated directly.
        """

        for rule in priority:
            for card in choices:
                if card is None or not _rule_matches_card(rule.card, card):
                    continue

                passes = self._eval_condition(rule, state, player, list_name)

                if passes:
                    # Mark the rule as having fired at least once. The
                    # ``rule_pruning`` module uses this signal during GA
                    # evolution to drop rules that never affect a buy/play
                    # decision across an entire fitness-eval window.
                    rule._fired = True
                    callback = getattr(self, "_decision_trace_callback", None)
                    if callback is not None:
                        try:
                            callback(list_name, rule, card, state, player)
                        except Exception as exc:
                            raise StrategyDecisionError(
                                f"Strategy {self.name!r}: {list_name} decision "
                                f"observer for {rule.card!r} failed"
                            ) from exc
                    return card

        return None

    # ------------------------------------------------------------------
    def choose_action(self, state, player, choices):
        if getattr(state, "_choosing_main_action_phase", False):
            for multiplier in getattr(self, "protected_multipliers", []):
                real = [card for card in choices if card is not None]
                selected = next((card for card in real if card.name == multiplier), None)
                if selected is not None and len([card for card in real if card.name != multiplier]) == 1:
                    return selected
        # Handle Trail reaction trigger: if Trail is the only real option
        # (on-gain/on-discard/on-trash reaction) and butterfly trick is
        # available, always play it so the Way fires.
        real = [c for c in choices if c is not None]
        if (len(real) == 1 and real[0].name == "Trail"
                and self._can_butterfly(state)
                and self._best_butterfly_target(state, player, real[0].cost.coins + 1)):
            return real[0]
        result = self._choose_from_priority(self.action_priority, choices, state, player, "action")
        if result is not None:
            return result

        if any(card is None for card in choices):
            return None

        # Fallback: play unexpected action cards not covered by any priority rule
        # (e.g. cards gained via Swindle or other opponent effects).
        unexpected = [
            c for c in choices
            if c is not None and not _rules_cover_card(self.action_priority, c)
        ]
        if not unexpected:
            return None
        return self._score_unexpected_action(unexpected, player)

    @staticmethod
    def _score_unexpected_action(unexpected: list[Card], player: PlayerState) -> Optional[Card]:
        """Pick the safest unexpected action to play.

        Prefers cantrips (+Action and +Card), then non-terminals, then terminals
        scored by net resources delivered (cards, coins, buys). A cantrip
        replaces itself in hand, so it's strictly safer than a terminal.
        """
        non_terminals = [c for c in unexpected if c.stats.actions >= 1]
        if non_terminals:
            def _nt_score(c: Card) -> tuple:
                cantrip = 1 if c.stats.cards >= 1 else 0
                return (cantrip, c.stats.actions, c.stats.cards, c.stats.coins, c.stats.buys)
            return max(non_terminals, key=_nt_score)

        # Only terminals remain. Score by net resources delivered.
        def _t_score(c: Card) -> tuple:
            return (c.stats.cards, c.stats.coins, c.stats.buys)
        return max(unexpected, key=_t_score)

    def choose_treasure(self, state, player, choices):
        result = self._choose_from_priority(self.treasure_priority, choices, state, player, "treasure")
        if result is not None:
            return result

        # Fallback: play any unexpected treasure not in our priority list
        unexpected = [
            c for c in choices
            if c is not None and not _rules_cover_card(self.treasure_priority, c)
        ]
        return unexpected[0] if unexpected else None

    def choose_gain(self, state, player, choices):
        normal = self._choose_from_priority(self.gain_priority, choices, state, player, "gain")
        normal = self._collection_action_gain_choice(state, player, choices, normal)

        # Trail → Butterfly trick: buy Trail at $4 to gain a $5 card
        trail = next((c for c in choices if c is not None and c.name == "Trail"), None)
        if not trail or not self._can_butterfly(state):
            return normal

        target = self._best_butterfly_target(state, player, trail.cost.coins + 1)
        if not target:
            return normal

        if normal is None:
            return trail

        # Buy Trail if the butterfly target is higher priority than normal choice
        target_idx = self._gain_priority_index(target, state, player)
        normal_idx = self._gain_priority_index(normal.name, state, player)
        if target_idx < normal_idx:
            return trail

        return normal

    def _collection_action_gain_choice(self, state, player, choices, normal):
        """Prefer useful Action gains over low-value money while Collection is active."""

        if getattr(player, "collection_played", 0) <= 0:
            return normal

        if normal is not None and getattr(normal, "is_action", False):
            return normal

        if normal is not None and normal.name not in {"Copper", "Silver"}:
            return normal

        actions = [
            card
            for card in choices
            if card is not None
            and getattr(card, "is_action", False)
            and getattr(state, "supply", {}).get(card.name, 1) > 0
        ]
        if not actions:
            return normal

        def action_score(card: Card) -> tuple:
            priority = next(
                (
                    i for i, rule in enumerate(self.gain_priority)
                    if _rule_matches_card(rule.card, card)
                ),
                len(self.gain_priority),
            )
            return (
                -priority,
                card.cost.coins,
                card.stats.cards,
                card.stats.actions,
                card.stats.coins,
                card.stats.buys,
                card.name,
            )

        return max(actions, key=action_score)

    def choose_trash(self, state, player, choices):
        return self._choose_from_priority(self.trash_priority, choices, state, player, "trash")

    def choose_bounty_hunter_exile(self, state, player, choices):
        """Apply a strategy-specific Bounty Hunter exile order, if supplied.

        Returning ``None`` lets :class:`GeneticAI` fall back to the generic
        Bounty Hunter policy, so a partial or condition-gated list is safe.
        """
        choice = self._choose_from_priority(self.bounty_hunter_exile_priority, choices, state, player, "bounty_hunter_exile")
        if choice is not None:
            return choice
        from .card_policies import policy
        settings = policy(self, "bounty_hunter")
        if not settings:
            return None
        exiled = {c.name for c in player.exile}
        fresh = [c for c in choices if c.name not in exiled and (
            c.name in {"Curse", "Copper", "Estate", "Duchy", "Province"}
            or player.count(c.name) > settings.get("keep_good_copies", 1)
        )]
        if not settings.get("prefer_new_name", False) or not fresh:
            return None
        income = player.coins + sum(c.stats.coins for c in player.hand if state.is_treasure(c))
        price = settings.get("buy_breakpoint", 8)
        useful = [c for c in fresh if income - c.stats.coins < price <= income - c.stats.coins + 3]
        return min(useful or fresh, key=lambda c: (c.cost.coins, c.name))

    def choose_way(self, state, player, card, ways):
        """Choose a Way from ``way_policy``, or apply the default
        Trail→Butterfly heuristic when no policy rule matches.

        Each :class:`WayRule` matches when (a) its ``card_name`` equals the
        played card, (b) its ``condition`` (if any) passes, and (c) the named
        Way is present in ``ways``. The first matching rule wins.
        """
        for rule in self.way_policy:
            if rule.card_name != card.name:
                continue
            cond = rule.condition
            if cond is not None:
                try:
                    if not cond(state, player):
                        continue
                except Exception as exc:
                    raise StrategyDecisionError(
                        f"Strategy {self.name!r}: Way condition for "
                        f"{rule.card_name!r} / {rule.way_name!r} failed"
                    ) from exc
            for w in ways:
                if w is not None and getattr(w, "name", None) == rule.way_name:
                    return w

        return self._default_trail_butterfly_way(state, player, card, ways)

    def _default_trail_butterfly_way(self, state, player, card, ways):
        """Default heuristic: play Trail as Way of the Butterfly to gain a
        priority card costing $5.

        ``choose_gain`` and ``choose_action`` already bias toward gaining /
        playing Trail when ``_best_butterfly_target`` finds a target, so the
        Way picker must agree or the trick falls apart. Strategies can
        override this by setting an explicit ``WayRule`` for Trail.
        """
        if card.name != "Trail":
            return None
        target = self._best_butterfly_target(state, player, card.cost.coins + 1)
        if not target:
            return None
        for w in ways:
            if w and getattr(w, "name", None) == "Way of the Butterfly":
                return w
        return None

    # -- Butterfly helpers -------------------------------------------------
    def _can_butterfly(self, state):
        return any(
            getattr(w, "name", None) == "Way of the Butterfly"
            for w in (getattr(state, "ways", None) or [])
        )

    def _best_butterfly_target(self, state, player, target_cost):
        """Return the name of the highest-priority card at *target_cost* that
        is in supply and whose condition passes."""
        from dominion.cards.registry import get_card
        for rule in self.gain_priority:
            if state.supply.get(rule.card, 0) <= 0:
                continue
            card_obj = get_card(rule.card)
            if card_obj is None or card_obj.cost.coins != target_cost:
                continue
            if self._eval_condition(rule, state, player, "gain"):
                return rule.card
        return None

    def _gain_priority_index(self, card_name, state, player):
        """Return the index of *card_name* in gain_priority (condition passing), or inf."""
        for i, rule in enumerate(self.gain_priority):
            if rule.card != card_name:
                continue
            if self._eval_condition(rule, state, player, "gain"):
                return i
        return float("inf")

    # -- Card-specific tactical defaults -----------------------------------
    def _tactical_rules(self, state, player, kind: str) -> list[PriorityRule]:
        """The action or gain rules consulted this decision."""
        return list(getattr(self, f"{kind}_priority"))

    def _unspecified(
        self, state, player, kind: str, choices: list[Card],
        extra_rules: Iterable[PriorityRule] = (),
    ) -> list[Card]:
        """Cards no consulted rule covers ("Knights" covers every Knight)."""
        rules = self._tactical_rules(state, player, kind) + list(extra_rules)
        return [c for c in choices if not _rules_cover_card(rules, c)]

    def choose_gear_set_aside(self, state, player, choices):
        """Optional next-turn storage, independent of hand Action priorities."""
        return tactical_defaults.choose_next_turn_cards(state, player, choices, 2)

    def choose_courier_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Try Action preferences, then explicit Treasure preferences and tactics.

        Failed conditional rules exclude their cards from the fallback. A
        dedicated override may select any offered card or return None to pass.
        """
        actions = [
            c for c in choices
            if c.is_action or state.is_inherited_estate(player, c)
        ]
        choice = self.choose_action(state, player, actions + [None])
        if choice is not None:
            return choice
        treasures = [c for c in choices if state.is_treasure(c)]
        choice = self._choose_from_priority(
            self.treasure_priority, treasures, state, player, "treasure"
        )
        if choice is not None:
            return choice
        return tactical_defaults.choose_courier_target(
            player,
            self._unspecified(state, player, "action", choices, self.treasure_priority),
        )

    def choose_overlord_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Reuse action preferences, then rank supply targets independently.

        Override this method to distinguish copying from playing out of hand.
        Returning None requests the engine's shared fallback.
        """
        choice = self.choose_action(state, player, choices + [None])
        if choice is not None:
            return choice
        # Prefer unspecified cards over rules whose conditions did not pass.
        return tactical_defaults.choose_supply_action_target(
            state, player, self._unspecified(state, player, "action", choices) or choices
        )

    def choose_gain_effect(self, state, player, gained_card, choices):
        """Override simultaneous-effect order; existing fallback is first offered."""
        from .card_policies import policy
        first = policy(self, "gain_order").get("first")
        return next((e for e in choices if e.kind == first), choices[0] if choices else None)

    def choose_free_gain(self, state, player, choices, context):
        """Override for destination, hand, ownership, stage, or sacrifice.

        A separate list opts out of purchase preferences. Failed conditional
        priorities exclude their cards from the fallback where possible;
        mandatory gains still select a legal card when all rules fail.
        """
        if (getattr(self, "balanced_gain_source", None) is not None
                and context.source == self.balanced_gain_source):
            targets = dict(getattr(self, "balanced_gain_targets", []))
            eligible = [card for card in choices if card is not None
                        and card.name in targets and player.count_in_deck(card.name) < targets[card.name]]
            if eligible:
                return min(eligible, key=lambda card: player.count_in_deck(card.name) / targets[card.name])
            # An explicit source policy can intentionally decline a gain.
            return self.choose_gain(state, player, choices)
        rules = getattr(self, "free_gain_priority", None)
        if rules is None:
            choice = self.choose_gain(state, player, choices)
            if choice is None and context.source in {"Ironworks", "Engineer"}:
                return tactical_defaults.purchase_gain_fallback(choices, context.source)
            fallback = self._unspecified(state, player, "gain", choices)
        else:
            choice = self._choose_from_priority(rules, choices, state, player, "free_gain")
            fallback = [c for c in choices if not _rules_cover_card(rules, c)]
        if choice is not None:
            return choice
        return tactical_defaults.choose_free_gain(
            state, player, fallback or (choices if context.mandatory else []), context
        )

    def choose_remodel_option(self, state, player, options):
        # Preserve explicit trash priorities; otherwise compare complete pairs.
        trash = self.choose_trash(state, player, [c for c, _ in options])
        if any(trash is card for card, _ in options):
            choices = next(gains for c, gains in options if c is trash)
            return trash, self.choose_free_gain(state, player, choices,
                FreeGainContext.build(state, player, "Remodel", sacrificed=trash))
        return tactical_defaults.choose_remodel_option(
            state, player, options, self.choose_free_gain
        )
    def _choose_supply_target(self, state, player, choices, kind):
        rules = getattr(self, f"{kind}_target_priority")
        choice = self._choose_from_priority(rules, choices, state, player, f"{kind}_target")
        if choice is not None:
            return choice
        unspecified = [c for c in choices if not _rules_cover_card(rules, c)]
        return tactical_defaults.choose_supply_action_target(state, player, unspecified or choices)

    def choose_captain_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Use Captain-only conditional priorities, then shared supply tactics.

        Override this method for another policy. None requests the card's
        mandatory fallback; it does not decline a legal supply play.
        """
        return self._choose_supply_target(state, player, choices, "captain")

    def choose_band_of_misfits_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Use Band of Misfits-only priorities, independently of hand order."""
        return self._choose_supply_target(state, player, choices, "band_of_misfits")

    def choose_quartermaster_gain(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Reuse gain preferences, with a baseline when none selects a card.

        Override for mat-specific gains. Returning None from an override
        requests the engine's shared fallback.
        """
        return self.choose_free_gain(state, player, choices,
            FreeGainContext.build(state, player, "Quartermaster", "quartermaster"))

    def quartermaster_take_all(self, state, player, mat: list[Card]) -> bool:
        """Override to collect based on hand, game stage, or stored cards."""
        return tactical_defaults.quartermaster_should_collect(state, player, mat)

    def choose_watchtower_reaction(self, state, player, gained_card: Card) -> Optional[str]:
        """Default Watchtower reaction policy.

        Strategies should not have to rediscover that Watchtower trashes junk
        and topdecks newly gained engine cards. Victory cards stay in discard
        by default so they do not clog the next hand.
        """

        from .card_policies import policy
        settings = policy(self, "watchtower")
        if settings and gained_card.name == "Copper":
            income = sum(c.stats.coins for c in player.all_cards() if state.is_treasure(c))
            if income < settings.get("keep_copper_below_income", 0):
                return None
        if gained_card.name in {"Curse", "Copper", "Ruins"}:
            return "trash"
        if gained_card.is_victory and not gained_card.is_action:
            return None
        if gained_card.is_action or gained_card.is_treasure:
            if settings and len(player.hand) > settings.get("topdeck_hand_limit", 8):
                return None
            if settings and gained_card.is_action and not gained_card.stats.actions:
                if sum(c.is_action and not c.stats.actions for c in player.all_cards()) > settings.get("terminal_limit", 6):
                    return None
            if gained_card.cost.coins >= settings.get("topdeck_min_cost", 4):
                return "topdeck"
        return None

    def choose_card_to_topdeck_for_clerk(
        self, state, player, choices: list[Card]
    ) -> Optional[Card]:
        """Clerk attack response: put the least useful card on deck."""

        if not choices:
            return None

        from .card_policies import policy
        if policy(self, "clerk").get("dead_cards_first", False):
            dead = [c for c in choices if c.is_victory and not state.is_action(c) and not state.is_treasure(c)]
            if dead:
                return min(dead, key=lambda c: (c.cost.coins, c.name))
        def burden(card: Card) -> tuple:
            return (
                card.name not in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"},
                not (card.is_victory and not card.is_action and card.cost.coins <= 2),
                card.is_action,
                card.is_treasure,
                card.cost.coins,
                card.name,
            )

        return min(choices, key=burden)

    def should_play_clerk_reaction(self, state, player, clerk: Card | None = None) -> bool:
        """Play Clerk from hand at start of turn by default."""

        from .card_policies import policy
        return policy(self, "clerk").get("play_at_start", True)

    def choose_investment_mode(self, state, player, can_trash_treasure: bool) -> str:
        """Value self-trash using all live Treasure names in the actual hand.

        The positional flag means Investment itself can be trashed. Retain the
        historical keyword spelling for Python overrides; no second hand
        Treasure is removed. The conservative ordinary cash-out threshold is
        three names, discounted to two when the weakest Treasure name is
        repeated; this preserves the established ordinary-hand choices without
        pretending to remove another Treasure. Bounded settings are optional.
        """
        from .card_policies import investment_mode
        return investment_mode(self, state, player, can_trash_treasure)

    def choose_treasure_to_trash_for_investment(
        self, state, player, choices: list[Card]
    ) -> Optional[Card]:
        """Legacy compatibility selector; Investment never calls this hook.

        Kept for explicit Python callers. The engine's mandatory hand trash
        uses choose_trash; its second mode trashes Investment itself.
        """

        if not choices:
            return None
        coppers = [card for card in choices if card.name == "Copper"]
        if coppers:
            return coppers[0]
        return min(choices, key=lambda card: (card.cost.coins, card.name))


def create_big_money_strategy() -> EnhancedStrategy:
    """Classic Big Money strategy focusing on treasure acquisition."""
    strategy = EnhancedStrategy()
    strategy.name = "BigMoney"

    # Gain priorities
    strategy.gain_priority = [
        # Buy Province if we can afford it
        PriorityRule("Province"),
        # Buy Duchy late game
        PriorityRule("Duchy", PriorityRule.provinces_left("<=", 4)),
        # Buy Gold if we can afford it
        PriorityRule("Gold"),
        # Buy Silver if we can afford it and it's not too late
        PriorityRule("Silver", PriorityRule.provinces_left(">", 2)),
    ]

    # Simple treasure playing order
    strategy.treasure_priority = [
        PriorityRule("Gold"),
        PriorityRule("Silver"),
        PriorityRule("Copper"),
    ]

    return strategy


def create_chapel_witch_strategy() -> EnhancedStrategy:
    """Chapel/Witch engine strategy."""
    strategy = EnhancedStrategy()
    strategy.name = "ChapelWitch"

    # Action priorities
    strategy.action_priority = [
        # Chapel early for deck thinning
        PriorityRule(
            "Chapel",
            PriorityRule.and_(
                PriorityRule.turn_number("<=", 6),
                PriorityRule.or_(PriorityRule.has_cards(["Copper"], 1), PriorityRule.has_cards(["Estate"], 1)),
            ),
        ),
        # Village for actions
        PriorityRule("Village", PriorityRule.resources("actions", "<", 2)),
        # Witch for attacks
        PriorityRule(
            "Witch", PriorityRule.and_(PriorityRule.turn_number(">=", 3), PriorityRule.resources("actions", ">=", 1))
        ),
        # Laboratory for draw
        PriorityRule("Laboratory", PriorityRule.always_true()),
    ]

    # Gain priorities
    strategy.gain_priority = [
        # Victory cards
        PriorityRule("Province"),
        PriorityRule("Duchy", PriorityRule.provinces_left("<=", 5)),
        # Engine pieces
        PriorityRule(
            "Witch",
            PriorityRule.and_(PriorityRule.turn_number("<", 15), PriorityRule.has_cards(["Witch"], 0)),
        ),
        PriorityRule(
            "Chapel",
            PriorityRule.and_(PriorityRule.turn_number("<=", 4), PriorityRule.has_cards(["Chapel"], 0)),
        ),
        PriorityRule(
            "Laboratory",
            PriorityRule.and_(
                PriorityRule.turn_number("<", 12),
                PriorityRule.resources("actions", ">=", 1),
            ),
        ),
        PriorityRule(
            "Village",
            PriorityRule.and_(
                PriorityRule.turn_number("<", 12),
                PriorityRule.has_cards(["Village", "Laboratory", "Witch"], 2),
            ),
        ),
        # Treasure
        PriorityRule("Gold"),
        PriorityRule("Silver", PriorityRule.turn_number("<", 10)),
    ]

    # Treasure priorities
    strategy.treasure_priority = [
        PriorityRule("Gold"),
        PriorityRule("Silver"),
        PriorityRule("Copper"),
    ]

    # Trash priorities
    strategy.trash_priority = [
        PriorityRule("Curse"),
        PriorityRule("Estate", PriorityRule.provinces_left(">", 4)),
        PriorityRule(
            "Copper",
            PriorityRule.and_(PriorityRule.has_cards(["Silver", "Gold"], 3), PriorityRule.turn_number("<", 10)),
        ),
    ]

    return strategy


def create_village_smithy_lab_strategy() -> EnhancedStrategy:
    """Village/Smithy/Laboratory engine strategy."""
    strategy = EnhancedStrategy()
    strategy.name = "VillageSmithyLab"

    # Action priorities
    strategy.action_priority = [
        # Village first if low on actions
        PriorityRule("Village", PriorityRule.resources("actions", "<", 2)),
        # Laboratory for efficient draw
        PriorityRule("Laboratory", PriorityRule.resources("actions", ">=", 1)),
        # Smithy for draw
        PriorityRule("Smithy", PriorityRule.resources("actions", ">=", 1)),
    ]

    # Gain priorities
    strategy.gain_priority = [
        # Victory cards
        PriorityRule("Province"),
        PriorityRule("Duchy", PriorityRule.provinces_left("<=", 4)),
        # Engine pieces
        PriorityRule("Laboratory", PriorityRule.turn_number("<", 15)),
        PriorityRule("Village", PriorityRule.turn_number("<", 12)),
        PriorityRule("Smithy", PriorityRule.turn_number("<", 12)),
        # Treasure
        PriorityRule("Gold"),
        PriorityRule("Silver", PriorityRule.turn_number("<", 8)),
    ]

    # Treasure priorities
    strategy.treasure_priority = [
        PriorityRule("Gold"),
        PriorityRule("Silver"),
        PriorityRule("Copper"),
    ]

    return strategy
