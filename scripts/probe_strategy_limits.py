"""Replay small strategy decisions without changing the simulator.

Run from the checkout with PYTHONPATH=. python scripts/probe_strategy_limits.py.
These are observations, not assertions that today's behavior must persist.
"""

from copy import deepcopy
import json
from random import Random

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.challengers import Candidate, _butcher_plans, _kingdom
from dominion.analysis.draw_plans import draw_plans
from dominion.analysis.scoring_plans import scoring_plans
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from dominion.simulation.structured_genome import (
    KingdomInfo,
    _adjust_cap,
    normalize_menu,
)
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule
from dominion.strategy.strategies.wharf_bridge_chapel_village import (
    create_wharf_bridge_chapel_village,
)


def cards(*names):
    return [get_card(name) for name in names]


def names(cards):
    return [c.name for c in cards]


def position(*hand, strategy=None, supply=None):
    me = PlayerState(GeneticAI(strategy or EnhancedStrategy()))
    me.hand = cards(*hand)
    me.deck = cards(*(["Copper"] * 10))
    state = GameState([me], supply=supply or {"Province": 4, "Duchy": 5})
    state.log_callback = lambda *_: None
    state.phase = "action"
    me.buys = 1
    return state, me


def finish(state):
    state.phase = "treasure"
    state.handle_treasure_phase()
    state.handle_buy_phase()


class ExplicitChoices(EnhancedStrategy):
    """Ask for choices that might be overwritten, recording each request."""

    def __init__(self):
        super().__init__()
        self.requests = []

    def choose_action(self, state, player, choices):
        self.requests.append("pass")
        return None

    def should_play_vassal_action(self, state, player, card):
        self.requests.append("decline")
        return False

    def should_trash_mining_village(self, state, player):
        self.requests.append("trash")
        return True

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        self.requests.append(names(choices))
        return choices


def card_probes():
    state, me = position("Gold", "Gold")
    me.coin_tokens = 2
    get_card("Hunting Lodge").play_effect(state)
    yield "Hunting Lodge with two Gold and two Coffers", names(me.hand)

    for source in ("Throne Room", "King's Court", "Vassal"):
        strategy = ExplicitChoices()
        state, me = position(strategy=strategy)
        if source == "Vassal":
            me.deck.append(get_card("Smithy"))
        else:
            me.hand = cards("Smithy")
        get_card(source).play_effect(state)
        yield source, dict(requests=strategy.requests, cards_drawn=10 - len(me.deck))

    strategy = ExplicitChoices()
    state, me = position("Silver", "Copper", strategy=strategy)
    get_card("Cellar").play_effect(state)
    yield "Cellar", dict(requests=strategy.requests, discarded=names(me.discard))

    strategy = ExplicitChoices()
    state, me = position("Gold", "Gold", strategy=strategy)
    village = get_card("Mining Village")
    me.in_play.append(village)
    village.play_effect(state)
    yield (
        "Mining Village with two Gold",
        dict(requests=strategy.requests, bonus=me.coins),
    )

    state, me = position()
    me.coins = 6
    me.in_play = cards("Smithy")
    get_card("Scepter").play_effect(state)
    yield "Scepter with $6 and Smithy", dict(coins=me.coins, drawn=names(me.hand))

    state, me = position(supply={"Province": 3, "Smithy": 8})
    improve = get_card("Improve")
    me.in_play = [improve, *cards("Village", "Expand")]
    improve.on_cleanup_start(state)
    yield "Improve with Village and Expand", list(me.gained_cards_this_turn)

    state, me = position(supply={"Province": 3, "Gold": 5, "Copper": 20})
    me.coins, me.coin_tokens = 6, 1
    get_card("Ill-Gotten Gains").play_effect(state)
    yield "Ill-Gotten Gains at $6 with one Coffer", names(me.hand)

    for claim in (False, True):
        strategy = EnhancedStrategy()
        if claim:
            strategy.choose_card_modes = lambda *_: ["estate"]
        state, me = position(strategy=strategy, supply={"Estate": 3, "Province": 2})
        state.wild_hunt_pile_tokens = 6
        get_card("Wild Hunt").play_effect(state)
        yield (
            "Wild Hunt " + ("with mode override" if claim else "as played"),
            dict(
                gained=list(me.gained_cards_this_turn), vp=me.get_victory_points(state)
            ),
        )

    for source in ("Sculptor", "Workshop"):
        strategy = EnhancedStrategy()
        strategy.gain_priority = [Rule("Smithy")]
        strategy.free_gain_priority = [Rule("Silver")]
        state, me = position(
            strategy=strategy, supply={"Smithy": 8, "Silver": 30, "Province": 4}
        )
        get_card(source).play_effect(state)
        yield (
            f"{source} when buys prefer Smithy and free gains prefer Silver",
            list(me.gained_cards_this_turn),
        )


def scoring_probes():
    board = load_board("boards/butcher_sentry.txt")
    focus, player = max(
        draw_plans(board, Random(1)), key=lambda pair: len(pair[1].action_priority)
    )
    parent = Candidate(player.name, player.description, player, focal=focus)
    upgrade = next(
        c.player for c in scoring_plans(board, parent) if "contested" in c.label
    )
    old = next(_butcher_plans(board, _kingdom(board, classic=False))).player
    for label, strategy in (("money", old), ("draw", upgrade)):
        state, me = position("Gold", "Gold", "Gold", "Silver", strategy=strategy)
        get_card("Butcher").play_effect(state)
        finish(state)
        yield (
            f"Butcher {label} with $13 including Coffers",
            list(me.gained_cards_this_turn),
        )

    # Isolate whether an explicit free-gain target can affect the earlier
    # decision to sacrifice a Copper when no Province upgrade is possible.
    for force in (False, True):
        target = deepcopy(upgrade)
        target.free_gain_priority = [Rule("Candlestick Maker")]
        state, me = position(
            "Copper", strategy=target, supply={"Candlestick Maker": 10, "Province": 4}
        )
        if force:
            me.ai.choose_butcher_trash = lambda state, choices: choices[0]
        get_card("Butcher").play_effect(state)
        yield (
            "Copper to Candlestick Maker "
            + ("with exchange" if force else "as played"),
            dict(gained=list(me.gained_cards_this_turn), coffers=me.coin_tokens),
        )

    for force in (False, True):
        # Only the exchange changes. Keep the same purchase rules and play
        # through the real Butcher payment, gain and purchase paths.
        state, me = position("Artisan", "Gold", "Gold", strategy=upgrade)
        state.supply["Province"] = 1
        if force:
            me.ai.choose_butcher_trash = lambda state, choices: choices[0]
        get_card("Butcher").play_effect(state)
        finish(state)
        yield (
            "Last Province " + ("with exchange" if force else "as played"),
            dict(
                gained=list(me.gained_cards_this_turn), vp=me.get_victory_points(state)
            ),
        )

    state, me = position()
    me.buys, me.coins, me.coin_tokens = 2, 14, 2
    yield (
        "Two Province checks with $14 and two Coffers",
        dict(
            multi_buy_greening=Rule.multi_buy_greening("Province", 2, 15)(state, me),
            can_buy_copies=Rule.can_buy_copies("Province", 2)(state, me),
        ),
    )

    state, me = position("Gold", "Gold", "Bank")
    me.ai.strategy.treasure_priority = [Rule("Gold"), Rule("Bank")]
    projected = Rule.projected_coins(">=", 8)(state, me)
    state.phase = "treasure"
    state.handle_treasure_phase()
    yield "Two Gold then Bank", dict(projects_eight=projected, coins=me.coins)

    for save in (False, True):
        state, me = position(supply={"Masterpiece": 8, "Province": 3, "Silver": 30})
        me.ai.strategy.gain_priority = [
            Rule("Masterpiece", Rule.max_in_deck("Masterpiece", 1)),
            Rule("Province"),
        ]
        if save:
            me.ai.choose_overpay_amount = lambda *_: 0
        me.coins, me.buys = 11, 2
        state.phase = "buy"
        state.handle_buy_phase()
        yield (
            "Masterpiece " + ("without overpay" if save else "as played"),
            list(me.gained_cards_this_turn),
        )

    state, me = position(
        strategy=create_wharf_bridge_chapel_village(),
        supply={"Province": 3, "Wharf": 5, "Bridge": 8},
    )
    get_card("Bridge").play_effect(state)
    me.coins = 7
    state.phase = "buy"
    choices = state._get_affordable_cards(me)
    yield (
        "Wharf and Bridge at $7",
        dict(offered=names(choices), selected=me.ai.choose_buy(state, choices).name),
    )

    for allow in (False, True):
        strategy = EnhancedStrategy()
        strategy.allow_losing_pileout = allow
        strategy.gain_priority = [
            Rule("Province"),
            Rule("Duchy", Rule.provinces_left("==", 0)),
        ]
        me, rival = (
            PlayerState(GeneticAI(strategy)),
            PlayerState(GeneticAI(EnhancedStrategy())),
        )
        state = GameState([me, rival], supply={"Province": 1, "Duchy": 5})
        state.log_callback = lambda *_: None
        rival.hand = cards("Province", "Estate")
        me.coins, me.buys = 13, 2
        state.phase = "buy"
        state.handle_buy_phase()
        yield (
            "Two purchases " + ("without veto" if allow else "with veto"),
            dict(
                bought=list(me.bought_this_turn),
                scores=[p.get_victory_points(state) for p in state.players],
            ),
        )


def search_probes():
    strategy = EnhancedStrategy()
    strategy.gain_priority = [
        Rule("Gardens"),
        Rule("Copper"),
        Rule("Curse", Rule.provinces_left("<=", 1)),
    ]
    yield "Gardens menu before normalization", [r.card for r in strategy.gain_priority]
    normalize_menu(strategy, KingdomInfo.from_kingdom(["Gardens"]))
    yield "Gardens menu after normalization", [r.card for r in strategy.gain_priority]

    state, me = position()
    restricted = Rule(
        "Sentry", Rule.and_(Rule.max_in_deck("Sentry", 2), Rule.provinces_left(">", 5))
    )
    before = restricted.condition(state, me)
    _adjust_cap(restricted, Random(1))
    yield (
        "Sentry gate at four Provinces",
        dict(before=before, after=restricted.condition(state, me)),
    )

    # Hold the self-replacing draw and village fixed across the small kingdoms.
    for extra in ("Butcher", "Expand", "Woodcutter", "Candlestick Maker", "Colony"):
        board = BoardConfig(
            kingdom_cards=["Laboratory", "Village", get_card(extra).name]
        )
        builds = list(draw_plans(board, Random(1)))
        proposals = []
        if builds:
            focus, player = builds[0]
            parent = Candidate(player.name, player.description, player, focal=focus)
            proposals = list(scoring_plans(board, parent))
        yield (
            f"Laboratory, Village and {extra}",
            dict(draw=len(builds), scoring=len(proposals)),
        )


def observations():
    return dict([*card_probes(), *scoring_probes(), *search_probes()])


if __name__ == "__main__":
    print(json.dumps(observations(), indent=2))
