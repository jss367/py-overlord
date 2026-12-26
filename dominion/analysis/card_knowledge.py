"""Reusable, optional search hypotheses. Each builder makes fresh exportable policies."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal

from dominion.analysis.card_capabilities import kingdom_capabilities
from dominion.analysis.deck_plans import DeckPlan, compile_plan
from dominion.analysis.engine_archetypes import build_engine_seeds
from dominion.boards.loader import BoardConfig
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule as Rule


# Increment when changing executable proposals so resumable batches stay comparable.
KNOWLEDGE_VERSION = 2


@dataclass(frozen=True)
class Hypothesis:
    card: str
    proposal: str
    confidence: Literal["Moderate", "Low"]
    evidence: str
    build: Callable[[BoardConfig], Iterator[EnhancedStrategy]]
    guide: str | None = None


def _partners(board, target):
    cards = kingdom_capabilities(board.kingdom_cards)
    return sorted(
        (
            c
            for c in cards.values()
            if c.is_action
            and c.name != target
            and not c.is_multiplier
            and (c.draw or c.coins or c.buys or c.is_attack)
        ),
        key=lambda c: (-c.draw - c.coins - c.buys - c.is_attack, c.name),
    )


def _city_quarter(board):
    # Prefer the dual-purpose engine that motivated the timing experiment.
    for _, engine in sorted(
        build_engine_seeds(board), key=lambda pair: pair[0] != "Engine City Quarter"
    ):
        if any(rule.card == "City Quarter" for rule in engine.gain_priority):
            yield engine
            break
    partners = _partners(board, "City Quarter")
    if partners:
        partner = partners[0].name
        yield compile_plan(
            board,
            DeckPlan(
                "Action density",
                (("City Quarter", 2), (partner, 4)),
                silver=5,
            ),
        )


def _delayed_quarter(board):
    others = sorted(
        c.name
        for c in kingdom_capabilities(board.kingdom_cards).values()
        if c.is_action and c.name != "City Quarter"
    )
    if not others:
        return
    for player in _city_quarter(board):
        for rule in player.gain_priority:
            if rule.card == "City Quarter":
                rule.condition = Rule.and_(Rule.has_cards(others, 2), rule.condition)
        yield player


def _chapel(board):
    partner = next((c for c in _partners(board, "Chapel") if c.draw >= 2), None)
    for floor in (3, 7):
        build = (("Chapel", 1),)
        if partner:
            build += ((partner.name, 2),)
        player = compile_plan(
            board,
            DeckPlan(
                "Early thinning",
                build,
                opening="Chapel",
                copper_floor=floor,
                silver=6,
            ),
        )
        # Reuse the plan's actual trash rules, including endgame and economy gates.
        useful = Rule.or_(
            *(
                Rule.and_(Rule.card_in_hand(r.card), r.condition)
                for r in player.trash_priority
            )
        )
        # After villages and cantrips, try useful thinning before terminal draw.
        if partner and not partner.actions:
            player.action_priority.sort(key=lambda r: r.card != "Chapel")
        for rule in player.action_priority:
            if rule.card == "Chapel":
                rule.condition = Rule.and_(useful, rule.condition)
        yield player


def _kings_court(board):
    for partner in _partners(board, "King's Court")[:2]:
        # A failed first purchase must not let a $7 hand skip the target requirement.
        player = compile_plan(
            board,
            DeckPlan(
                "Repeated actions",
                (("King's Court", 2), (partner.name, 4)),
                silver=5,
            ),
        )
        for rule in player.gain_priority:
            if rule.card == "King's Court":
                rule.condition = Rule.and_(
                    Rule.has_cards([partner.name], 2), rule.condition
                )
        yield player


def _peddler(board):
    partner = next(
        (c for c in _partners(board, "Peddler") if c.actions and c.draw), None
    )
    if partner:
        yield compile_plan(
            board,
            DeckPlan(
                "Action density",
                (("Peddler", 5), (partner.name, 5)),
                peddler_actions=3,
                silver=5,
            ),
        )


def _baron(player):
    # Drawing with Crossroads must happen before Baron discards an Estate.
    player.action_priority = [Rule("Laboratory"), Rule("Crossroads"), Rule("Baron")]
    silver = next(r for r in player.gain_priority if r.card == "Silver")
    player.gain_priority.remove(silver)
    player.gain_priority.insert(-1, silver)


def _artisan(player):
    player.free_gain_priority = [
        Rule(
            "Butcher",
            Rule.and_(
                Rule.pile_count("Laboratory", "==", 0),
                Rule.provinces_left(">=", 2),
                Rule.max_in_deck("Butcher", 1),
            ),
        ),
        Rule("Sentry", Rule.max_in_deck("Sentry", 2)),
        Rule("Laboratory"),
        Rule("Silver"),
    ]
    player.action_priority.append(Rule("Butcher"))


def _collection(player):
    player.gain_priority.insert(
        0,
        Rule(
            "Village",
            Rule.and_(
                Rule.card_in_play("Collection"),
                Rule.turn_number("<", 12),
                Rule.provinces_left(">", 4),
                Rule.has_cards(["Collection"], 2),
            ),
        ),
    )


def _city(player):
    priority = (
        "City",
        "Colony",
        "Clerk",
        "Province",
        "Duchy",
        "Gardens",
        "Peddler",
        "Silver",
    )
    player.gain_priority = [Rule(name) for name in priority]


def _tea_house(player):
    player.action_priority.insert(0, Rule("City Quarter"))


def _lesson(
    card,
    source,
    proposal,
    evidence,
    build,
    *,
    gains=(),
    opening=None,
    gold_first=False,
    score_turn=1,
    silver=8,
    estate=2,
    extra=(),
    adjust=None,
    prophecy=None,
    trait=None,
    discount=None,
    confidence="Low",
    family="Guide experiment",
):
    """Transfer a small combination, never a board identity or a saved opponent."""
    plan = DeckPlan(
        family,
        build,
        opening=opening,
        gains=gains,
        gold_first=gold_first,
        score_turn=score_turn,
        silver=silver,
    )
    required = {name for name, _ in build}.union(extra)

    def candidates(board):
        if not required.issubset(board.kingdom_cards):
            return
        if prophecy and board.prophecy != prophecy:
            return
        if trait and board.traits.get(trait[0]) != trait[1]:
            return
        if discount is not None and board.card_cost_reduction != discount:
            return
        player = compile_plan(board, plan)
        if estate != 2:
            for rule in player.gain_priority:
                if rule.card == "Estate":
                    rule.condition = Rule.provinces_left("<=", estate)
        if adjust:
            adjust(player)
        # DeckPlan labels describe the unmodified order. Report the actual recipe
        # when we replace it or rearrange scoring and economy priorities.
        if adjust in (_city, _baron):
            player.description = "Purchase order • " + ", ".join(
                r.card for r in player.gain_priority
            )
        yield player

    return Hypothesis(
        card, proposal, confidence, evidence, candidates, source + ".html"
    )


_CHALLENGE = "challenger-search-results"

GUIDE_LESSONS = (
    _lesson(
        "River Shrine",
        "soothsayer-ronin-panic",
        "Under Panic, open River Shrine and build Soothsayer and Ronin before adding Plaza and Butcher.",
        "The Panic guide combines Gold gains, thinning and refill. This tests that core without the overpay sequence.",
        (
            ("Soothsayer", 1),
            ("River Shrine", 1),
            ("Ronin", 1),
            ("Soothsayer", 2),
            ("Plaza", 1),
            ("Butcher", 1),
            ("Plaza", 2),
        ),
        opening="River Shrine",
        silver=5,
        estate=3,
        prophecy="Panic",
    ),
    _lesson(
        "City",
        "lisbon-strategy-guide",
        "With Colonies available, prioritize emptying City before buying Colonies, then press Clerk.",
        "Lisbon used the City and Clerk piles to threaten a short game against slower Colony engines.",
        (("City", 10), ("Clerk", 10), ("Gardens", 8), ("Peddler", 10)),
        extra=("Colony", "Platinum"),
        adjust=_city,
    ),
    _lesson(
        "Tea House",
        "tea-house-kind-emperor-strategy-guide",
        "Under Kind Emperor, buy two Tea Houses and play City Quarter before Imperial Envoy. Leave City Quarter out of purchases.",
        "The guide relied on free City Quarters. The simulator still chooses Prophecy gains.",
        (("Tea House", 2), ("Fortune Hunter", 1), ("Imperial Envoy", 2)),
        extra=("City Quarter",),
        prophecy="Kind Emperor",
        adjust=_tea_house,
    ),
    _lesson(
        "Anvil",
        "bilbao-strategy-guide",
        "When Fool’s Gold has Rich, use three Anvils and collect Feodums alongside the Silver gains.",
        "Bilbao linked the Rich trait to Feodum scoring. The follow-up trashing plan lost to this approach.",
        (("Anvil", 3), ("Feodum", 8), ("Fool's Gold", 10)),
        trait=("Fool's Gold", "Rich"),
    ),
    _lesson(
        "Magnate",
        "engine-generation",
        "On discounted Colony boards, combine Workers’ Village and Magnate with King’s Court and Bank.",
        "The Oslo engine beat the earlier specialist. This smaller experiment tests its draw and payload package only.",
        (
            ("Workers' Village", 2),
            ("Magnate", 2),
            ("King's Court", 2),
            ("Bank", 2),
            ("Workers' Village", 5),
            ("Magnate", 5),
        ),
        extra=("Colony", "Platinum"),
        discount=1,
        score_turn=14,
        family="Repeated actions",
    ),
    _lesson(
        "Sentry",
        "adaptive-refinement",
        "Pair Sentry with Hunting Party and Bazaar and add Candlestick Maker for extra Buys.",
        "The refined deck scored 61.6% against the specialist. This tests a smaller combination without Vassal.",
        (("Sentry", 2), ("Hunting Party", 3), ("Bazaar", 2), ("Candlestick Maker", 1)),
    ),
    _lesson(
        "Baron",
        "baron-crossroads-guide",
        "Play Laboratory and Crossroads before spending an Estate with Baron. Prefer Silver to Crossroads.",
        "The Baron plan scored 70.5% against omission on its original board. Other plans were competitive.",
        (("Laboratory", 10), ("Baron", 2), ("Crossroads", 3)),
        gold_first=True,
        adjust=_baron,
        confidence="Moderate",
    ),
    _lesson(
        "Militia",
        "first-game-strategy-guide",
        "Pair Militia with Market and skip competing terminal draw.",
        "On First Game the three-copy plan scored 71.7% against Smithy money with one Militia.",
        (("Market", 3), ("Militia", 3)),
        gold_first=True,
        confidence="Moderate",
    ),
    _lesson(
        "Market",
        "adaptive-refinement",
        "Compare a slower Market and Militia build that takes Gold first.",
        "A five-Market variation won a small retest. Its advantage may depend on the opponent.",
        (("Market", 5), ("Militia", 4)),
        gold_first=True,
        score_turn=5,
    ),
    _lesson(
        "Witch",
        _CHALLENGE,
        "Try two Witches ahead of Gold and take Estates at three Provinces left.",
        "The money plan scored 70.8% against the Chapel and Witch benchmark.",
        (("Witch", 2),),
        estate=3,
        confidence="Moderate",
    ),
    _lesson(
        "Courtier",
        _CHALLENGE,
        "Buy Gold before a pair of Courtiers and start taking Estates at three Provinces left.",
        "Double Courtier money scored 58.4% against the Minion and Courtier specialist.",
        (("Courtier", 2),),
        estate=3,
        gold_first=True,
        confidence="Moderate",
    ),
    _lesson(
        "Margrave",
        _CHALLENGE,
        "Take Gold ahead of two Margraves and keep buying Silver for economy.",
        "Gold before Margrave scored 59.6% against the Stables and Highway specialist.",
        (("Margrave", 2),),
        gold_first=True,
        confidence="Moderate",
    ),
    _lesson(
        "Workshop",
        _CHALLENGE,
        "Buy Workshops but use their gains for Gardens, then Estates.",
        "A counter for contested Gardens. The original counter scored 90.1% against Workshop First Gardens but only 28.1% against Big Money.",
        (("Workshop", 4), ("Gardens", 8)),
        gains=(("Gardens", 0), ("Estate", 0)),
        score_turn=12,
    ),
    _lesson(
        "Ironworks",
        _CHALLENGE,
        "Play Groundskeeper before Ironworks and gain Mill separately from engine purchases.",
        "Suzhou favored free Victory gains. This adaptation omits the retired Great Hall.",
        (("Groundskeeper", 4), ("Ironworks", 3), ("Mill", 4)),
        opening="Ironworks",
        gains=(("Mill", 0), ("Estate", 0)),
        score_turn=12,
    ),
    _lesson(
        "Artisan",
        "sentry-artisan-strategy-guide",
        "Use Artisan to gain up to two Sentries and then Laboratories.",
        "The published engine uses different priorities for buying and gaining draw.",
        (("Artisan", 1), ("Sentry", 2), ("Laboratory", 7)),
        gains=(("Sentry", 2), ("Laboratory", 0), ("Silver", 0)),
    ),
    _lesson(
        "Butcher",
        "multiple-provinces-with-butcher",
        "Gain one Butcher with Artisan when Laboratories run out and at least two Provinces remain.",
        "The shared-pile finish uses an upgrade and a purchase in one turn. This tests the gain timing only.",
        (("Artisan", 1), ("Sentry", 2), ("Laboratory", 7)),
        extra=("Butcher",),
        adjust=_artisan,
    ),
    _lesson(
        "Collection",
        "collection-swindler-strategy-guide",
        "Open Swindler and buy Villages for tokens with multiple Collections and one in play.",
        "The original rush used two Swindlers and four Collections. Its removal test also changed other buys.",
        (("Swindler", 2), ("Collection", 4), ("Village", 2)),
        opening="Swindler",
        score_turn=12,
        adjust=_collection,
    ),
    _lesson(
        "Monument",
        "groundskeeper-margrave-strategy-guide",
        "Try early Monument income with Fishing Village and Margrave before adding Library.",
        "The original deck won 214 of 300 games against its Monument omission.",
        (
            ("Fishing Village", 1),
            ("Monument", 1),
            ("Margrave", 1),
            ("Fishing Village", 4),
            ("Library", 2),
        ),
        opening="Silver",
    ),
    _lesson(
        "Soothsayer",
        "old-witch-rabble-strategy-guide",
        "Open Silver, then combine Warehouse filtering with two Soothsayers and Spices.",
        "The overall tournament winner still struggled against an Old Witch and Haggler alternative.",
        (("Warehouse", 1), ("Soothsayer", 2), ("Spices", 5)),
        opening="Silver",
        score_turn=8,
    ),
    _lesson(
        "Bandit Camp",
        "kolkata-strategy-guide",
        "Put Gold before Bandit Camp, Stables and a single Bard.",
        "Independent Kolkata searches converged on Bandit Camp and one Bard.",
        (("Bandit Camp", 1), ("Stables", 2), ("Bard", 1)),
        gold_first=True,
    ),
    _lesson(
        "Scholar",
        "hyderabad-strategy-guide",
        "Open Silver, limit Scholar to one and keep buying Stockpile.",
        "Hyderabad used Progress. The Stockpile recovery cycle may transfer without that Prophecy.",
        (("Scholar", 1), ("Stockpile", 8)),
        opening="Silver",
        gold_first=True,
    ),
    _lesson(
        "Figurine",
        "ninja-watchtower-figurine-strategy-guide",
        "Open Ninja and Watchtower, then put Gold ahead of Figurine.",
        "The Museum study found the third Figurine less urgent than Gold. This tests a smaller package.",
        (("Ninja", 1), ("Watchtower", 1), ("Figurine", 3)),
        opening="Ninja",
        gold_first=True,
    ),
    _lesson(
        "Kitsune",
        "recruiter-kitsune-strategy-guide",
        "Buy Kitsune before Recruiter, with Courtyard for cheap draw.",
        "The Great Leader plan won 554 of 600 games against the Recruiter-first alternative. Other Prophecies may change the timing.",
        (("Kitsune", 1), ("Recruiter", 1), ("Courtyard", 6)),
        silver=2,
    ),
    _lesson(
        "Mine",
        "kimberley-mine-engine-strategy-guide",
        "Take a first Mine early with Platinum available and use Laboratory for draw.",
        "Kimberley rewarded trashing through Tomb and Sewers. The Mine comparison also changed the opening.",
        (("Mine", 1), ("Laboratory", 4)),
        extra=("Platinum", "Colony"),
    ),
    _lesson(
        "Wharf",
        "albuquerque-strategy-guide",
        "Build two Wharves before adding King’s Court and Bridge.",
        "Albuquerque used Wharf for draw and Buys across turns and Bridge for discounts.",
        (("Wharf", 2), ("King's Court", 2), ("Bridge", 4)),
        family="Repeated actions",
    ),
    _lesson(
        "Bounty Hunter",
        "displace-gold-or-wayfarer",
        "Open with Bounty Hunter and Supplies, then add a second Supplies.",
        "The Displace study used this opening on both splits. Its later Way of the Sheep decisions are separate.",
        (("Bounty Hunter", 1), ("Supplies", 2)),
        gold_first=True,
    ),
    _lesson(
        "Quartermaster",
        "port-moresby-strategy-guide",
        "Try Messenger and Trail before building toward three Quartermasters.",
        "Port Moresby used this opening with Fountain. This proposal leaves out the landmark-specific Copper buys.",
        (("Messenger", 1), ("Trail", 1), ("Quartermaster", 3)),
    ),
)

CARD_KNOWLEDGE = (
    Hypothesis(
        "City Quarter",
        "Wait for two other Action cards before buying City Quarter.",
        "Moderate",
        "Across 32 boards the score against omission rose from 5.8% to 38.8%. "
        "On 14 boards the delayed plan never bought it.",
        _delayed_quarter,
        "city-quarter-and-chapel.html",
    ),
    Hypothesis(
        "Chapel",
        "Play Chapel only when a card in hand meets the plan’s trash rules.",
        "Low",
        "Chapel removed nothing on 2,743 of 5,421 plays. The benefit of skipping "
        "those plays remains unproven.",
        _chapel,
        "city-quarter-and-chapel.html",
    ),
    Hypothesis(
        "King's Court",
        "Buy two copies of a promising Action before buying King’s Court.",
        "Low",
        "A multiplier needs a partner in hand. The two-copy threshold is untested.",
        _kings_court,
    ),
    Hypothesis(
        "Peddler",
        "Build with an Action that draws and provides Actions, then buy Peddler "
        "with at least three Actions in play.",
        "Low",
        "Three Actions reduce the printed $8 price to $2. The best timing is unproven.",
        _peddler,
    ),
    *GUIDE_LESSONS,
)


def knowledge_candidates(board):
    """Offer alternatives without changing existing candidates or consuming search RNG."""
    for idea in CARD_KNOWLEDGE:
        if idea.card in board.kingdom_cards:
            for player in idea.build(board):
                player.knowledge_proposal = idea.proposal
                player.description = f"{idea.proposal} {player.description}"
                yield idea.card, player
