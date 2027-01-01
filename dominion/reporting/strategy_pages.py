"""Render registered strategies as static HTML pages."""

import ast
from dataclasses import dataclass, field
from html import escape
import inspect
from pathlib import Path
from shutil import copyfile
import textwrap
from typing import Any, Iterable, Mapping

from dominion.allies.registry import ALLY_TYPES
from dominion.cards.base_card import CardType
from dominion.cards.dark_ages.ruins import RUIN_VARIANT_NAMES
from dominion.cards.registry import get_all_card_names, get_card
from dominion.events.registry import EVENT_TYPES
from dominion.landmarks.registry import LANDMARK_TYPES
from dominion.projects.registry import PROJECT_TYPES
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.ways.registry import WAY_TYPES
from dominion.reporting.strategy_instructions import DecisionInstructions, decision_instructions
from dominion.reporting.strategy_links import PageLink, strategy_slug
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule, WayRule
from dominion.strategy.strategy_loader import StrategyLoader
from dominion.strategy.retirement import Retirement


@dataclass(frozen=True)
class RenderedStrategy:
    display_name: str
    slug: str
    strategy: EnhancedStrategy
    source_path: str
    factory_name: str
    references: dict[str, list[str]]
    compatible_boards: tuple[PageLink, ...] = field(default_factory=tuple)
    retirement: Retirement | None = None


@dataclass(frozen=True)
class CuratedStrategyGuide:
    """Metadata for a hand-authored guide that lives beside generated pages."""

    filename: str
    display_name: str
    description: str
    kingdom_cards: tuple[str, ...]
    source_label: str
    strategy_slugs: tuple[str, ...] = ()


CURATED_STRATEGY_GUIDES = (
    CuratedStrategyGuide(
        filename="patrol-and-mill.html",
        display_name="Patrol and Mill against Bridge engines",
        description="How to open on either split, time Gold and Duchy purchases, and use Patrol to keep scoring as the deck fills with green cards.",
        kingdom_cards=("Patrol", "Laboratory", "Library", "Upgrade", "Courtier",
                       "Trading Post", "Bridge", "Mill", "Shanty Town", "Pawn"),
        source_label="Two-player simulations with standard starting decks",
    ),
    CuratedStrategyGuide(
        filename="city-quarter-and-chapel.html",
        display_name="Why City Quarter and Chapel scored poorly",
        description="When to wait on City Quarter, what Chapel trashed, and why the comparison opponent matters.",
        kingdom_cards=("City Quarter", "Chapel", "Flag Bearer", "Monument", "Bridge", "Smithy"),
        source_label="Two-player purchase experiments on 64 random kingdoms",
    ),
    CuratedStrategyGuide(
        filename="soothsayer-ronin-panic.html",
        display_name="Soothsayer and Ronin on the Riverboat and Panic board",
        description="Open River Shrine and Silver. See when to overpay at $6 or $7, when to feed Stonemason to Rice Broker and how Imperial Envoy compares.",
        kingdom_cards=("Stonemason", "Riverboat", "Plaza", "Poet", "River Shrine", "Butcher",
                       "Imperial Envoy", "Rice Broker", "Ronin", "Soothsayer"),
        source_label="Two-player search with Gold Mine set aside and 25,899 replayed $6 decisions",
        strategy_slugs=("soothsayer-ronin", "soothsayer-ronin-double-plaza"),
    ),
    CuratedStrategyGuide(
        filename="displace-gold-or-wayfarer.html",
        display_name="When to Displace Gold or Wayfarer for a Province",
        description="Open Bounty Hunter and Supplies, buy Wayfarer for $3 and decide when to use Displace or Way of the Sheep. Includes a test of Animal Fair for extra Buys.",
        kingdom_cards=("Supplies", "Camel Train", "Bounty Hunter", "Displace", "Falconer",
                       "Gatekeeper", "Hunting Lodge", "Paddock", "Wayfarer", "Animal Fair"),
        source_label="Two-player games with Gamble and Way of the Sheep",
        strategy_slugs=("bounty-hunter-displace",),
    ),
    CuratedStrategyGuide(
        filename="strategy-search-limits.html",
        display_name="Where Dominion Strategy Search Rules Out Choices",
        description="Replayed turns and a source index of choices made by cards, strategy defaults, deck generators and tournament filters.",
        kingdom_cards=("Butcher", "Throne Room", "Vassal", "Sentry", "Artisan", "Laboratory",
                       "Candlestick Maker", "Hunting Lodge", "Scepter", "Sculptor"),
        source_label="Code audit and controlled simulator decisions",
    ),
    CuratedStrategyGuide(
        filename="multiple-provinces-with-butcher.html",
        display_name="How to Gain Two Provinces with Butcher and Artisan",
        description="When to take Candlestick Maker, when to gain Butcher and how to protect an $8 purchase while upgrading a card into a Province.",
        kingdom_cards=("Candlestick Maker", "Vassal", "Bureaucrat", "Gardens", "Smithy",
                       "Throne Room", "Butcher", "Laboratory", "Sentry", "Artisan"),
        source_label="Paired games comparing extra Buys, Copper upgrades and direct Province gains",
        strategy_slugs=("sentry-artisan", "sentry-artisan-butcher"),
    ),
    CuratedStrategyGuide(
        filename="discovering-draw-engines.html",
        display_name="Finding the Sentry and Artisan Engine from the Board Alone",
        description="How blind search builds a draw deck, then tests buying two Provinces or gaining one with an upgrade before buying another.",
        kingdom_cards=("Laboratory", "Sentry", "Artisan", "Throne Room", "Candlestick Maker",
                       "Butcher", "Smithy", "Hunting Party", "Bazaar"),
        source_label="Equal game budgets, reversed starting seats and separate matches against the hand-built decks",
        strategy_slugs=("sentry-artisan", "sentry-artisan-butcher"),
    ),
    CuratedStrategyGuide(
        filename="adaptive-refinement.html",
        display_name="Can Small Changes Improve a Winning Dominion Deck?",
        description="How promising decks earn more experiments, which variations reached the finals and what they scored against hidden specialists.",
        kingdom_cards=("Market", "Militia", "Old Witch", "Margrave", "Workers' Village", "Magnate",
                       "Workshop", "Gardens", "Groundskeeper", "Ironworks"),
        source_label="Two search methods with identical opening rounds on ten kingdoms and repeated trials on three",
    ),
    CuratedStrategyGuide(
        filename="engine-generation.html",
        display_name="Building Dominion Engines from the Cards on the Board",
        description="How the search balances draw and Actions, chains attacks and plans big scoring turns, with results from ten kingdoms.",
        kingdom_cards=("Anvil", "Workers' Village", "Magnate", "Bank", "King's Court", "Margrave",
                       "Monument", "Squire", "Recruiter", "Old Witch", "Rabble", "Highway"),
        source_label="A comparison of two strategy generators with the same game budget and repeat searches on three boards",
    ),
    CuratedStrategyGuide(
        filename="rival-evaluation.html",
        display_name="Choosing a Dominion Deck Against Stronger Rivals",
        description="A ten-board test of early head-to-head matches, with identical opening rounds and repeated searches on four kingdoms.",
        kingdom_cards=("Gardens", "Workshop", "Groundskeeper", "Ironworks", "Crossroads",
                       "Old Witch", "Rabble", "Magnate", "Hoard", "Hunting Party", "Margrave"),
        source_label="Fresh paired games against hidden players and the previous recommendations",
    ),
    CuratedStrategyGuide(
        filename="sentry-artisan-strategy-guide.html",
        display_name="Sentry and Artisan | What to Buy and When",
        description="Choose a buy by money and deck counts. Check what to gain with Artisan and adjust both lists when the other player competes for Laboratories or Artisans.",
        kingdom_cards=("Candlestick Maker", "Vassal", "Bureaucrat", "Gardens", "Smithy",
                       "Throne Room", "Butcher", "Laboratory", "Sentry", "Artisan"),
        source_label="Two independent 4,000-game comparisons and controlled changes to the engine",
        strategy_slugs=("sentry-artisan",),
    ),
    CuratedStrategyGuide(
        filename="butcher-sentry-smithy-comparison.html",
        display_name="How Butcher and Smithy Beat Single Smithy",
        description="When to take Butcher, when to keep the Coffers and how two different draw cards performed against the original Smithy deck.",
        kingdom_cards=("Candlestick Maker", "Vassal", "Bureaucrat", "Gardens", "Smithy",
                       "Throne Room", "Butcher", "Laboratory", "Sentry", "Artisan"),
        source_label="Two strategy searches and two independent 4,000-game comparisons with the original player",
        strategy_slugs=("double-smithy",),
    ),
    CuratedStrategyGuide(
        filename="refinement-benchmark.html",
        display_name="Which Decks Should Get More Search Trials?",
        description="A six-board comparison of cheap purchases and a third refinement candidate on matched blind searches.",
        kingdom_cards=(),
        source_label="Matched searches and seat-balanced games",
    ),
    CuratedStrategyGuide(
        filename="blind-strategy-search.html",
        display_name="Finding Dominion Strategies from the Board Alone",
        description="Ten kingdoms, two searches with equal game budgets and a final test against hidden opponents. Includes repeat runs on Suzhou and Workshop with Gardens.",
        kingdom_cards=("Groundskeeper", "Crossroads", "Ironworks", "Great Hall", "Workshop", "Gardens",
                       "Militia", "Market", "Witch", "Courtier", "Stables", "Margrave", "Hunting Party", "Magnate"),
        source_label="Independent tests of exported players with both starting seats on each shuffle",
    ),
    CuratedStrategyGuide(
        filename="challenger-search-results.html",
        display_name="Finding Stronger Strategies on Eight Dominion Boards",
        description="Four recommended changes, a Workshop counterstrategy, and three boards where the original player held up. Includes the search command and fresh tests against other opponents.",
        kingdom_cards=("Groundskeeper", "Ironworks", "Great Hall", "Mill", "Witch",
                       "Courtier", "Margrave", "Workshop", "Gardens", "Wharf", "Smithy", "Militia"),
        source_label="Eight fixed matchups, fresh seat-balanced games and independent comparisons against Big Money",
        strategy_slugs=("suzhou-great-hall-engine", "double-witch-early-estates",
                        "double-courtier-money", "gold-before-margrave", "buy-workshop-gain-gardens"),
    ),
    CuratedStrategyGuide(
        filename="oslo-reflective-proposals-and-final-recommendations.html",
        display_name="Oslo: Reflective Proposals and Final Search Recommendations",
        description="Fresh comparisons of saved reflective proposals, final assisted recommendations and genetic-only controls, with paired results and uncertainty across search runs.",
        kingdom_cards=("Anvil", "Watchtower", "Monument", "Workers' Village", "Magnate",
                       "Hoard", "Grand Market", "Bank", "Expand", "King's Court"),
        source_label="Locked saved candidates and fresh seat-balanced repository simulations",
        strategy_slugs=("oslo-workers-village-magnate-refined-engine",
                        "oslo-workers-village-magnate-multi-colony-engine"),
    ),
    CuratedStrategyGuide(
        filename="oslo-reflective-shared-budget-benchmark.html",
        display_name="Oslo: Reflective Search with Equal Game Allowances",
        description="Five-seed comparison under shared game allowances, with fresh matchups, uncertainty, actual spending and opponent-specific results.",
        kingdom_cards=("Anvil", "Watchtower", "Monument", "Workers' Village", "Magnate",
                       "Hoard", "Grand Market", "Bank", "Expand", "King's Court"),
        source_label="Recorded shared-budget search, locked recommendations and fresh seat-balanced games",
        strategy_slugs=("oslo-workers-village-magnate-refined-engine",
                        "oslo-workers-village-magnate-multi-colony-engine"),
    ),
    CuratedStrategyGuide(
        filename="oslo-strategic-genome-coverage.html",
        display_name="Oslo: Search Policy Coverage and Reference Equivalence",
        description="Typed policies reproduce both strong Oslo references across 200 paired games and 62,070 decisions, with resource, gain, play and export boundary checks.",
        kingdom_cards=("Workers' Village", "Magnate", "King's Court", "Bank", "Anvil",
                       "Grand Market", "Watchtower"),
        source_label="Seeded decision equivalence audit and policy boundary tests",
        strategy_slugs=("oslo-workers-village-magnate-refined-engine",
                        "oslo-workers-village-magnate-multi-colony-engine"),
    ),
    CuratedStrategyGuide(
        filename="oslo-reflective-strategy-search-pilot.html",
        display_name="Oslo: Reflective Strategy Search with Subscription Access",
        description="Three-seed pilot of subscription-backed reflective proposals versus genetic search, with fresh opponent panels, direct matchups, uncertainty and actual simulation costs.",
        kingdom_cards=("Workers' Village", "Magnate", "King's Court", "Bank", "Anvil",
                       "Grand Market", "Watchtower"),
        source_label="Recorded Codex reflection, validated strategic plans and seat-balanced simulator games",
        strategy_slugs=("oslo-workers-village-magnate-refined-engine",
                        "oslo-workers-village-magnate-multi-colony-engine"),
    ),
    CuratedStrategyGuide(
        filename="stables-highway-strategy-guide.html",
        display_name="Stables, Highway and Margrave: Strategy Guide",
        description="A user-supplied Hinterlands kingdom, a two-Margrave treasure recommendation, comparison with engine and reaction alternatives, and fresh validation with uncertainty.",
        kingdom_cards=("Develop", "Guard Dog", "Weaver", "Cartographer", "Haggler", "Highway",
                       "Inn", "Margrave", "Stables", "Witch's Hut"),
        source_label="Reproducible policy search, finalist round robin and fresh seat-balanced validation",
        strategy_slugs=("stables-highway-best-found",),
    ),
    CuratedStrategyGuide(
        filename="capitalism-and-inheritance-rules-and-policy-compatibility.html",
        display_name="Capitalism and Inheritance: Current Rules and Policy Compatibility",
        description="Explicit printed coin classification, distinct Estate and set-aside plays, Duration ownership regressions and 1,440 matched compatibility games on separate engine fingerprints.",
        kingdom_cards=("Courtier", "Stables", "Spice Merchant", "Counterfeit", "Moneylender", "Minion", "Merchant", "Cargo Ship", "Church", "Archive"),
        source_label="Publisher rules, physical engine regressions and 1,440 matched games",
    ),
    CuratedStrategyGuide(
        filename="remaining-named-card-decisions-and-rules.html",
        display_name="Remaining Card Decisions: Rules and Tactical Evaluation",
        description="Fourteen fixed-priority decision comparisons, scoped rules fixes, fresh validation and seventeen registered strategy compatibility checks; existing preferences retained; later type-rule compatibility evidence linked separately.",
        kingdom_cards=("Courtier", "Courier", "Knights", "Rogue", "Stables", "Spice Merchant",
                       "Armory", "Artificer", "Scheme", "Chapel", "Junk Dealer", "Counterfeit",
                       "Moneylender", "Minion", "Trader", "Groom", "Replace", "Wild Hunt", "Hoard"),
        source_label="Publisher rules, physical engine scenarios and 29,280 seeded games",
    ),
    CuratedStrategyGuide(
        filename="gain-effect-ordering-and-searchable-card-policies.html",
        display_name="Ordering Gain Effects and Searching Card Policies",
        description="Owner-ordered gain events, live Investment accounting, bounded genome parameters and 17,280 seeded games with frozen selections, rejected regressions and capped-game sensitivity.",
        kingdom_cards=("Watchtower", "Clerk", "Investment", "Bounty Hunter", "Sleigh",
                       "Sheepdog", "Cargo Ship", "Barge", "Torturer"),
        source_label="Official rules, physical gain scenarios and fresh seat-balanced policy comparisons",
        strategy_slugs=("lisbon-investment-rush", "black-cat-and-livery-board-ox-engine",
                        "black-cat-and-livery-board-fisherman-infirmary", "black-cat-and-livery-board-cavalry-horses",
                        "collection-swindler-rush", "selective-envoy-collection", "village-envoy-collection-engine"),
    ),
    CuratedStrategyGuide(
        filename="ironworks-and-engineer-contextual-gain-evaluation.html",
        display_name="Ironworks and Engineer: Contextual Gains and Policy Evaluation",
        description="Separate purchase and free-gain priorities, live Ironworks bonuses, Engineer's sequential gains, locked policy comparisons and registered strategy compatibility checks with uncertainty.",
        kingdom_cards=("Ironworks", "Engineer", "Village", "Smithy", "Laboratory", "Market",
                       "Festival", "Witch", "Militia", "Moat", "Watchtower"),
        source_label="Official rules, physical engine scenarios and seat-balanced repository simulations",
        strategy_slugs=("suzhou-groundskeeper-engine", "taskmaster-workforce-best",
                        "recruiter-kitsune-courtyard-engine", "recruiter-kitsune-counterfeit-money",
                        "recruiter-kitsune-six-courtyards"),
    ),
    CuratedStrategyGuide(
        filename="barge-sleigh-and-torturer-policy-evaluation.html",
        display_name="Barge, Sleigh and Torturer: Timing and Reaction Policy Evaluation",
        description="Strategy timing/reaction overrides, rules corrections, 19,200 seeded study games, rejected Torturer response, fresh validation and six registered strategy reevaluations with uncertainty and capped-game sensitivity.",
        kingdom_cards=("Barge", "Sleigh", "Torturer", "Village", "Workshop", "Smithy",
                       "Militia", "Chapel", "Market", "Watchtower"),
        source_label="Official rules, engine scenarios and seat-balanced repository simulations",
        strategy_slugs=("black-cat-and-livery-board-ox-engine", "black-cat-and-livery-board-fisherman-infirmary",
                        "black-cat-and-livery-board-cavalry-horses", "collection-swindler-rush",
                        "selective-envoy-collection", "village-envoy-collection-engine"),
    ),
    CuratedStrategyGuide(
        filename="card-reactions-investment-and-exile-evaluation.html",
        display_name="Watchtower, Clerk, Investment and Bounty Hunter: Tactical Evaluation",
        description="Four-stage decision scenarios and 7,200 seeded games distinguish connected hooks from measured tactics, with locked recommendations, fresh validation, regressions and explicit unreviewed coverage.",
        kingdom_cards=("Watchtower", "Clerk", "Investment", "Bounty Hunter", "Village",
                       "Smithy", "Laboratory", "Witch", "Militia", "Moat"),
        source_label="Recorded decision scenarios, evidence inventory and seat-balanced policy comparisons",
    ),
    CuratedStrategyGuide(
        filename="free-gains-and-quartermaster-policy-evaluation.html",
        display_name="Free Gains and Quartermaster: Tactical Policy Evaluation",
        description="October 8 rerun of Workshop, Remodel, Anvil, and Quartermaster policies in 13,200 seeded games, with input provenance, uncertainty, regressions, preserved historical outcomes, and Port Moresby reevaluation.",
        kingdom_cards=("Workshop", "Remodel", "Anvil", "Quartermaster"),
        source_label="Targeted rules scenarios and seat-balanced repository simulations",
        strategy_slugs=("port-moresby-quartermaster-money", "port-moresby-double-quartermaster-money", "port-moresby-copper-mat-money"),
    ),
    CuratedStrategyGuide(
        filename="trashing-discard-and-next-turn-card-decisions.html",
        display_name="Trashing, Discarding, and Saving Cards for the Next Turn",
        description="Shared Gear and Haven decisions, mandatory and optional selection rules, card conservation, and fixed-seed comparisons with uncertainty and regressions.",
        kingdom_cards=("Gear", "Haven", "Chapel", "Junk Dealer", "Anvil", "Village",
                       "Smithy", "Laboratory", "Militia", "Market"),
        source_label="Card rules, tactical regression tests and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="supply-action-selection-evaluation.html",
        display_name="Choosing Supply Actions: Captain, Band of Misfits and Overlord",
        description="Dedicated target preferences, legal-menu audits, targeted scenarios and fixed-seed comparisons of shared supply Action decisions, with uncertainty and remaining rules defects.",
        kingdom_cards=("Captain", "Band of Misfits", "Overlord", "Chapel", "Village",
                       "Smithy", "Militia", "Witch", "Laboratory", "Market", "Festival", "Moat"),
        source_label="Rules audit, regression scenarios and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="cobbler-shepherd-strategy-comparison.html",
        strategy_slugs=("cobbler-shepherd-growth",),
        display_name="Cobbler and Shepherd: Strategy Comparison",
        description="A focused test of gaining extra Shepherds with Cobbler, including purchase timing, hand-aware gains, Estate fuel and independent validation against the original recommendation.",
        kingdom_cards=("Faithful Hound", "Guardian", "Herbalist", "Monastery", "Secret Cave",
                       "Exorcist", "Shepherd", "Cobbler", "Crypt", "Tragic Hero"),
        source_label="Focused search and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="shepherd-tragic-hero-strategy-guide.html",
        strategy_slugs=("shepherd-tragic-hero-best-found",),
        display_name="Shepherd and Tragic Hero: Strategy Guide",
        description="The original draw-and-money study for this Night-card kingdom, with rule corrections and validation; see the Cobbler and Shepherd comparison for the updated recommendation.",
        kingdom_cards=("Faithful Hound", "Guardian", "Herbalist", "Monastery", "Secret Cave",
                       "Exorcist", "Shepherd", "Cobbler", "Crypt", "Tragic Hero"),
        source_label="Official card rules and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="collection-swindler-strategy-guide.html",
        display_name="Collection and Swindler: Strategy Guide",
        description="A searched Collection scoring rush, followed by a dedicated 92,000-game Village and Imperial Envoy challenge with independent validation.",
        kingdom_cards=("Fishmonger", "Sleigh", "Tent", "Ghost Town", "Swindler", "Village", "Collection", "Imperial Envoy", "Merchant Ship", "Mystic"),
        source_label="User-selected kingdom, official rules and seat-balanced simulations",
    ),
    CuratedStrategyGuide(
        filename="hunting-grounds-ghost-ship-strategy-guide.html",
        display_name="Hunting Grounds and Ghost Ship: Ten Previously Unused Cards",
        description="A kingdom verified against current and historical strategy sources, with searched purchase priorities and independent simulation results.",
        kingdom_cards=("Farming Village", "Hunting Grounds", "Menagerie", "Raze",
                       "Apprentice", "Woodcutter", "Ghost Ship", "Cache", "Quarry", "Bishop"),
        source_label="Historical usage audit, seat-balanced search and held-out validation",
    ),
    CuratedStrategyGuide(
        filename="strategy-retirement-review.html",
        display_name="Strategy Retirement Review: Confirmed Replacements and Archive",
        description="Fresh comparisons on fixed boards identify redundant strategies to archive while preserving benchmarks, competitive variants, and historical links.",
        kingdom_cards=("Torturer", "Inn", "Patrician", "Collection", "Village", "Smithy"),
        source_label="Seeded simulations, confirmation matches, and reproducible evidence",
    ),
    CuratedStrategyGuide(
        filename="strategy-retirement-and-rebuild-comparison.html",
        display_name="When to Retire a Strategy: Rebuild Comparison",
        description=(
            "Seeded Rebuild Rush comparisons and a proposed policy for retaining "
            "research strategies while curating recommendations."
        ),
        kingdom_cards=("Forager", "Rebuild", "Skulk"),
        source_label="Seat-balanced repository simulations and catalog policy proposal",
    ),
    CuratedStrategyGuide(
        filename="ninja-watchtower-figurine-strategy-guide.html",
        display_name="Ninja, Watchtower and Figurine: Museum Colony Strategy Guide",
        description=(
            "A reproducible search over 488,000 games comparing Treasure draw, "
            "Stables engines, attacks and Museum scoring with Platinum and Colony "
            "-- plus a one-field ablation of every setting in the published policy."
        ),
        kingdom_cards=("Catapult", "Watchtower", "Conclave", "Harbor Village", "Innkeeper",
                       "Ninja", "Silk Merchant", "Figurine", "Pendant", "Stables"),
        source_label="Seat-balanced simulations, held-out validation and official card rules",
    ),
    CuratedStrategyGuide(
        filename="jerusalem-strategy-guide.html",
        display_name="Jerusalem: Board and Strategy Guide",
        description=(
            "The ten strongest previously unused piles, six card-rules defects the "
            "audit found, and a searched Scrying Pool engine validated at 79% over "
            "3,000 held-out games -- plus the three piles that do nothing for it."
        ),
        kingdom_cards=(
            "Goons", "Sea Hag", "Governor", "Ambassador", "Minion", "Old Witch",
            "Scrying Pool", "Fortress", "Ill-Gotten Gains", "Bridge Troll",
        ),
        source_label="Recorded card-usage audit and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="suzhou-groundskeeper-strategy-guide.html",
        display_name="Suzhou: A Board Built for Groundskeeper",
        description=(
            "A kingdom designed so Groundskeeper is the best card on it, the "
            "searched engine that exploits it, one-field ablations, and "
            "reproducible commands."
        ),
        kingdom_cards=(
            "Crossroads", "Great Hall", "Mill", "Village", "Bridge",
            "Ironworks", "Groundskeeper", "Laboratory", "Market", "Nobles",
        ),
        source_label="Printed-rule card audit and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="recruiter-kitsune-strategy-guide.html",
        display_name="Recruiter and Kitsune with Great Leader: Strategy Guide",
        description=(
            "A searched Courtyard engine for the ten-card Recruiter and Kitsune "
            "kingdom, including opening choices, card interactions, and validation."
        ),
        kingdom_cards=(
            "Recruiter", "Kitsune", "Inventor", "Treasurer", "Villa", "Village",
            "Courtyard", "Counterfeit", "Anvil", "Engineer",
        ),
        source_label="User-selected kingdom, official rules, and seeded simulations",
    ),
    CuratedStrategyGuide(
        filename="ten-strongest-unused-cards.html",
        display_name="Ten Strongest Cards Without Runnable Strategies",
        description=(
            "An opinionated shortlist of powerful unused cards, ranked by standard "
            "Dominion strength and versatility, with reasons and simulator caveats."
        ),
        kingdom_cards=(
            "Recruiter", "Goons", "Governor", "Ambassador", "Scrying Pool",
            "Black Market", "Kitsune", "Inventor", "Treasurer", "Villa",
        ),
        source_label="Verified catalog coverage and qualitative strategy assessment",
    ),
    CuratedStrategyGuide(
        filename="sentry-hunting-party-strategy-guide.html",
        display_name="Sentry and Hunting Party: Board and Strategy Guide",
        description="Ten previously unused piles, a reproducible search, and validated purchase and play priorities.",
        kingdom_cards=("Bazaar", "Hunting Party", "Sentry", "Merchant", "Poacher",
                       "Candlestick Maker", "Conspirator", "Bureaucrat", "Artisan", "Vassal"),
        source_label="Recorded card-usage audit and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="minion-courtier-strategy-guide.html",
        display_name="Minion and Courtier: Board and Strategy Guide",
        description="Ten different previously unused piles, competing Minion and Courtier plans, and held-out validation.",
        kingdom_cards=("Minion", "Courtier", "Diplomat", "Baron", "Shanty Town",
                       "Secret Passage", "Replace", "Trading Post", "Conclave", "Native Village"),
        source_label="Recorded card-usage audit and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="old-witch-rabble-strategy-guide.html",
        display_name="Old Witch and Rabble: Board and Strategy Guide",
        description="Ten more previously unused piles, curse and draw strategies, and independent validation games.",
        kingdom_cards=("Old Witch", "Rabble", "Recruiter", "Silk Merchant", "Spices",
                       "Squire", "Caravan", "Warehouse", "Haggler", "Soothsayer"),
        source_label="Recorded card-usage audit and seat-balanced repository simulations",
    ),
    CuratedStrategyGuide(
        filename="groundskeeper-margrave-strategy-guide.html",
        display_name="Groundskeeper Margrave: Board and Strategy Guide",
        description=(
            "Ten hand-picked previously unused piles, a searched and validated "
            "Margrave/Library/Monument engine, and the evidence that the "
            "board's Groundskeeper plans are a trap."
        ),
        kingdom_cards=(
            "Cellar", "Oasis", "Fishing Village", "Moneylender", "Monument",
            "Junk Dealer", "Library", "Margrave", "Groundskeeper",
            "Border Village",
        ),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="random-unused-card-kingdom-guide.html",
        display_name="Random Unused Card Kingdom: Board and Strategy Guide",
        description=(
            "Ten randomly selected previously unused piles, a tested buying "
            "and play policy, and reproducible strategy comparisons."
        ),
        kingdom_cards=(
            "Bauble", "Fishmonger", "Embassy", "Catacombs", "University",
            "Tent", "Cursed Village", "Counting House", "Shepherd", "Fairgrounds",
        ),
        source_label="Recorded random draw, repository simulations, and official rules",
    ),
    CuratedStrategyGuide(
        filename="hyderabad-strategy-guide.html",
        display_name="Hyderabad Strategy Search Guide",
        description=(
            "Stockpile and Scholar money with Progress: simulator corrections, "
            "search methods, confirmation results, and score-aware closing."
        ),
        kingdom_cards=("Stockpile", "Scholar", "River Shrine", "Village Green"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="lisbon-strategy-guide.html",
        display_name="Lisbon Strategy Search Guide",
        description=(
            "City and Clerk pile pressure: gain priorities, comparisons against "
            "Colony engines, and the rejected action-order finalist."
        ),
        kingdom_cards=("City", "Clerk", "Colony", "Collection", "Peddler"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="oslo-strategy-guide.html",
        display_name="Discounted Oslo Strategy Search Guide",
        description=(
            "Workers' Village and Magnate engine: King's Court targets, "
            "four-Colony scoring turns, and comparison with earlier policies."
        ),
        kingdom_cards=("Workers' Village", "Magnate", "King's Court", "Bank", "Anvil"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="albuquerque-strategy-guide.html",
        display_name="Albuquerque Strategy Search Guide",
        description=(
            "Masquerade into a Wandering Minstrel / Wharf / Bridge / King's Court "
            "engine: card audit, why the first engine seeds lost to money, hand "
            "search, island evolution, and confirmation."
        ),
        kingdom_cards=("Masquerade", "Wandering Minstrel", "Wharf", "Bridge", "King's Court"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="port-moresby-strategy-guide.html",
        display_name="Port Moresby Strategy Search Guide",
        description=(
            "Quartermaster money and Fountain scoring: board rules audit, "
            "search results, and confirmation after simulator corrections."
        ),
        kingdom_cards=("Quartermaster", "Barbarian", "Messenger", "Trail", "Sculptor"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="kolkata-strategy-guide.html",
        display_name="Kolkata Strategy Search Guide",
        description=(
            "Stables and Bard money on the Knights board: Knights, Artificer, "
            "Armory and Scheme rules audit, seed and island-model search "
            "results, and confirmation tournaments."
        ),
        kingdom_cards=("Stables", "Bard", "Bandit Camp", "Knights", "Artificer"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="bilbao-strategy-guide.html",
        display_name="Bilbao Strategy Search Guide",
        description=(
            "Anvil, Rich Fool's Gold and Feodum money: board rules audit, "
            "hand local search, island evolution, and confirmation results."
        ),
        kingdom_cards=("Anvil", "Fool's Gold", "Feodum", "Shaman", "Hermit"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="bilbao-shaman-feodum-mill-strategy-guide.html",
        display_name="Bilbao Shaman Feodum Mill Guide",
        description=(
            "Trashing Feodums with Shaman and Hermit for Silvers: why the mill "
            "loses to Bilbao Best Found, every variant tried, and the numbers."
        ),
        kingdom_cards=("Shaman", "Feodum", "Hermit", "Fool's Gold", "Anvil"),
        source_label="Repository strategy search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="lucky-coin-lookahead-audit.html",
        display_name="Lucky Coin Decision Planning: Validation Pending",
        description=(
            "Shared decision planning and historical audits; performance needs "
            "revalidation after correcting Mining Road income."
        ),
        kingdom_cards=("Tea House", "Secluded Shrine", "Spice Merchant", "Daimyo", "Mining Road"),
        source_label="Saved decisions, sampled continuations, and fresh player pilots",
    ),
    CuratedStrategyGuide(
        filename="lucky-coin-ruins-strategy-guide.html",
        display_name="Lucky Coin and Ruins: Validation Pending",
        description=(
            "Historical Tea House and Shrine candidates for a custom start; "
            "all recorded comparisons used incorrect Mining Road income."
        ),
        kingdom_cards=("Tea House", "Highwayman", "Mining Road", "Daimyo", "Secluded Shrine"),
        source_label="Seat-balanced strategy search and official publisher rules",
    ),
    CuratedStrategyGuide(
        filename="tea-house-kind-emperor-strategy-guide.html",
        display_name="Tea House and Kind Emperor Strategy Guide",
        description=(
            "Opening and play guide for Tea House income, free City Quarters, "
            "Imperial Envoy draw, and early Provinces, with simulation results."
        ),
        kingdom_cards=("Tea House", "City Quarter", "Imperial Envoy", "Fortune Hunter"),
        source_label="Repository simulation and official card rules",
    ),
    CuratedStrategyGuide(
        filename="mine-guildhall-strategy-guide.html",
        display_name="Mine and Guildhall Strategy Investigation",
        description=(
            "Dedicated combo search: treasure upgrades, Mastermind, free Mines, "
            "and confirmed comparisons against the Tea House engine."
        ),
        kingdom_cards=("Mine", "Mastermind", "Tea House", "City Quarter", "Imperial Envoy"),
        source_label="Dedicated simulation search and controlled comparisons",
    ),
    CuratedStrategyGuide(
        filename="kimberley-mine-engine-strategy-guide.html",
        display_name="Kimberley Mine Engine Guide",
        description=(
            "A Colony board built around Mine: climb Copper to Platinum in hand, "
            "with Sewers, Tomb, Priest, and Market Square paying out on every trash."
        ),
        kingdom_cards=("Mine", "Throne Room", "Priest", "Market Square", "Platinum", "Colony"),
        source_label="Repository board search and recorded simulation results",
    ),
    CuratedStrategyGuide(
        filename="cursed-band-biding-time-strategy-guide.html",
        display_name="Cursed Band and Biding Time Strategy Guide",
        description=(
            "Practical board guide: rush Cursed Band for Loot, activate Biding Time, "
            "manage Baths, and threaten a two-pile ending."
        ),
        kingdom_cards=(
            "Band of Misfits",
            "Experiment",
            "King's Cache",
            "Poet",
            "Trader",
        ),
        source_label="Repository simulation and card rules",
    ),
    CuratedStrategyGuide(
        filename="baron-crossroads-guide.html",
        display_name="When to Buy Baron on the Crossroads Board",
        description="Compare Baron openings with money, draw engines and Gardens, including a direct test of skipping Baron.",
        kingdom_cards=("Baron", "Crossroads", "Laboratory", "Village", "Smithy", "Moat",
                       "Gardens", "Distant Lands", "Vassal", "Merchant"),
        source_label="Seat-balanced strategy comparisons",
    ),
    CuratedStrategyGuide(
        filename="poor-house-shelters-strategy-guide.html",
        display_name="Poor House, Squire and Shelters Strategy Guide",
        description=(
            "How to play the Poor House and Squire engine, with comparisons "
            "against Pillage money, Graverobber and Hunting Grounds decks."
        ),
        kingdom_cards=("Poor House", "Squire", "Forager", "Storeroom", "Death Cart",
                       "Count", "Graverobber", "Pillage", "Altar", "Hunting Grounds"),
        source_label="Seat-balanced strategy comparisons",
    ),
    CuratedStrategyGuide(
        filename="first-game-strategy-guide.html",
        display_name="First Game Strategy Search Guide",
        description=(
            "Militia money with Markets beats the Smithy/Militia community answer "
            "about 72% head-to-head on the base-set First Game kingdom; search "
            "stages, finalist matrix, and why every other card lost."
        ),
        kingdom_cards=("Militia", "Market", "Smithy", "Village", "Remodel"),
        source_label="Repository strategy search and recorded simulation results",
    ),
)

CURATED_STRATEGY_GUIDES_DIRECTORY = Path(__file__).with_name(
    "curated_strategy_guides"
)


def _tagged_condition_source(condition) -> str:
    """Return the explicit, serializable source attached to a condition."""

    if isinstance(condition, str):
        return condition
    return str(getattr(condition, "_source", ""))


def _callable_source(condition) -> str:
    """Recover readable source for a hand-written callable when possible."""

    if not callable(condition):
        return ""
    try:
        return textwrap.dedent(inspect.getsource(condition)).strip()
    except (OSError, TypeError):
        return ""


def _callable_expression(condition, source: str) -> ast.AST | None:
    """Extract a lambda or a single-return function's predicate expression."""

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    if functions:
        if len(functions) == 1 and len(functions[0].body) == 1:
            statement = functions[0].body[0]
            if isinstance(statement, ast.Return):
                return statement.value
        return None

    lambdas = [node for node in ast.walk(tree) if isinstance(node, ast.Lambda)]
    if lambdas:
        return lambdas[0].body
    return None


def _closure_values(condition) -> dict[str, object]:
    if not callable(condition):
        return {}
    try:
        return inspect.getclosurevars(condition).nonlocals
    except TypeError:
        return {}


def _humanize_identifier(value: str) -> str:
    return value.strip("_").replace("_", " ").capitalize()


def _callable_condition_label(condition) -> str:
    """Derive a useful title from a custom condition's enclosing helper."""

    qualified_name = str(getattr(condition, "__qualname__", ""))
    parts = qualified_name.split(".<locals>.")
    candidate = parts[-2].split(".")[-1] if len(parts) > 1 else parts[-1].split(".")[-1]
    if candidate in {"condition", "_condition", "<lambda>", "__init__", ""}:
        return "Custom condition"

    label = _humanize_identifier(candidate)
    parameters = []
    for name, value in _closure_values(condition).items():
        if isinstance(value, (str, int, float, bool)):
            parameters.append(f"{name.strip('_').replace('_', ' ')}: {value}")
    if parameters:
        label += f" ({'; '.join(parameters)})"
    return label


def _condition_label(condition) -> str:
    if condition is None:
        return "Always"

    source = _tagged_condition_source(condition)
    if source:
        try:
            node = ast.parse(source, mode="eval").body
            try:
                return _humanize_condition_node(node)
            except (ValueError, TypeError):
                return _humanize_python_condition(node)
        except (SyntaxError, ValueError, TypeError):
            return source

    callable_source = _callable_source(condition)
    expression = _callable_expression(condition, callable_source)
    if expression is not None:
        try:
            return _humanize_python_condition(
                expression,
                values=_closure_values(condition),
            )
        except (ValueError, TypeError):
            pass
    return _callable_condition_label(condition)


_OPERATOR_LABELS = {
    "<": "less than",
    "<=": "at most",
    ">": "more than",
    ">=": "at least",
    "==": "exactly",
    "!=": "not",
}


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    raise ValueError("Unsupported condition call")


def _literal_args(node: ast.Call) -> list[object]:
    return [ast.literal_eval(argument) for argument in node.args]


def _count_phrase(label: str, op: str, amount: int) -> str:
    return f"{label}: {_OPERATOR_LABELS.get(op, op)} {amount}"


def _card_list_phrase(cards: Iterable[str]) -> str:
    values = list(cards)
    if not values:
        return "the listed cards"
    if len(values) == 1:
        return values[0]
    return f"{', '.join(values[:-1])} or {values[-1]}"


def _humanize_condition_node(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id.strip("_").replace("_", " ").capitalize()
    if not isinstance(node, ast.Call):
        raise ValueError("Condition is not a call")

    name = _call_name(node)
    if name == "not_" and len(node.args) == 1:
        arg = node.args[0]
        if isinstance(arg, ast.Call) and _call_name(arg) == "uncontested_piles":
            return f"Some copies missing from {_card_list_phrase(_literal_args(arg)[0])} are outside your deck"
    if name in {"and_", "or_"}:
        joiner = " and " if name == "and_" else " or "
        phrases = []
        for argument in node.args:
            if isinstance(argument, ast.Constant) and argument.value is None:
                continue
            phrase = _humanize_condition_node(argument)
            if name == "and_" and isinstance(argument, ast.Call) and _call_name(argument) == "or_":
                phrase = f"({phrase})"
            phrases.append(phrase)
        return joiner.join(phrases)

    args = _literal_args(node)
    if name == "always_true":
        return "Always"
    if name == "provinces_left":
        return _count_phrase("Provinces remaining", str(args[0]), int(args[1]))
    if name == "colonies_left":
        return _count_phrase("Colonies remaining", str(args[0]), int(args[1]))
    if name == "can_buy_copies":
        return f"You have the Buys and money including Coffers for {args[1]} copies of {args[0]} in the Supply"
    if name == "multi_buy_greening":
        card, copies, turn = args
        return (
            f"You have enough money and Buys for {copies} copies of {card}, "
            f"already own one, or have reached turn {turn}"
        )
    if name == "turn_number":
        return _count_phrase("Turn number", str(args[0]), int(args[1]))
    if name == "resources":
        resources = {
            "actions": "Actions available",
            "buys": "Buys available",
            "coins": "Coins available",
            "potions": "Potions available",
            "hand_size": "Cards in hand",
        }
        label = resources.get(str(args[0]), str(args[0]).replace("_", " ").capitalize())
        return _count_phrase(label, str(args[1]), int(args[2]))
    if name == "has_cards":
        cards, amount = args
        label = _card_list_phrase(cards)
        if int(amount) <= 0:
            return f"You own no {label}"
        return f"You own at least {amount} total copies of {label}"
    if name == "has_no_cards":
        return f"You own no {_card_list_phrase(args[0])}"
    if name == "max_in_deck":
        card_name, amount = args
        if int(amount) == 1:
            return f"You do not own {card_name}"
        return f"You own fewer than {amount} copies of {card_name}"
    if name == "card_in_play":
        return f"{args[0]} is in play"
    if name == "card_in_hand":
        return f"{args[0]} is in hand"

    count_labels = {
        "actions_in_play": "Actions in play",
        "actions_gained_this_turn": "Actions gained this turn",
        "cards_gained_this_turn": "Cards gained this turn",
        "actions_in_hand": "Actions in hand",
        "terminals_in_hand": "Terminal Actions in hand",
        "treasures_in_hand": "Treasures in hand",
        "projected_coins": "Coins including Coffers and Treasures in hand",
        "excess_actions": "Spare Actions",
        "empty_piles": "Empty Supply piles",
        "deck_size": "Deck size",
        "score_diff": "Victory-point lead",
    }
    if name in count_labels:
        return _count_phrase(count_labels[name], str(args[0]), int(args[1]))
    if name == "uncontested_piles":
        return f"You own all copies removed from the following piles ({', '.join(args[0])})"
    if name == "treasure_value_in_deck":
        return _count_phrase("Total value of Treasures you own", str(args[0]), int(args[1]))
    if name == "deck_group_diff":
        left, right, op, amount = args
        return _count_phrase(
            f"({' + '.join(left)}) minus ({' + '.join(right)}) in your deck", str(op), int(amount)
        )
    if name == "pile_count":
        return _count_phrase(f"{args[0]} cards remaining", str(args[1]), int(args[2]))
    if name == "action_density":
        return f"Action density is {_OPERATOR_LABELS.get(str(args[0]), args[0])} {args[1]}%"
    if name == "deck_count_diff":
        return _count_phrase(
            f"{args[0]} count minus {args[1]} count",
            str(args[2]),
            int(args[3]),
        )
    raise ValueError(f"Unknown condition helper: {name}")


_COMPARISON_LABELS = {
    ast.Lt: "less than",
    ast.LtE: "at most",
    ast.Gt: "more than",
    ast.GtE: "at least",
    ast.Eq: "exactly",
    ast.NotEq: "not",
    ast.Is: "is",
    ast.IsNot: "is not",
    ast.In: "is among",
    ast.NotIn: "is not among",
}


def _resolved_value(node: ast.AST, values: dict[str, object]) -> object:
    if isinstance(node, ast.Name) and node.id in values:
        return values[node.id]
    return ast.literal_eval(node)


def _call_argument(node: ast.Call, index: int, values: dict[str, object]) -> object:
    return _resolved_value(node.args[index], values)


def _deck_count_card(node: ast.AST, values: dict[str, object]) -> str | None:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    if node.func.attr not in {"count_in_deck", "count"} or not node.args:
        return None
    try:
        return str(_call_argument(node, 0, values))
    except (ValueError, TypeError):
        if isinstance(node.args[0], ast.Name):
            return node.args[0].id
        return None


def _supply_count_card(node: ast.AST, values: dict[str, object]) -> str | None:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    owner = node.func.value
    if (
        node.func.attr != "get"
        or not isinstance(owner, ast.Attribute)
        or owner.attr != "supply"
        or not node.args
    ):
        return None
    try:
        return str(_call_argument(node, 0, values))
    except (ValueError, TypeError):
        return None


def _remaining_pile_label(card_name: str) -> str:
    plurals = {"Colony": "Colonies", "Duchy": "Duchies", "Province": "Provinces"}
    return f"{plurals.get(card_name, card_name + ' cards')} remaining"


def _humanize_python_value(node: ast.AST, values: dict[str, object]) -> str:
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.Name):
        if node.id in values and isinstance(values[node.id], (str, int, float, bool)):
            return str(values[node.id])
        return _humanize_identifier(node.id)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return _card_list_phrase(
            _humanize_python_value(item, values) for item in node.elts
        )
    if isinstance(node, ast.Attribute):
        attributes = {
            "turn_number": "Turn number",
            "provinces_left": "Provinces remaining",
            "colonies_left": "Colonies remaining",
            "actions": "Actions available",
            "buys": "Buys available",
            "coins": "Coins available",
            "potions": "Potions available",
            "hand": "Cards in hand",
            "in_play": "Cards in play",
        }
        return attributes.get(node.attr, _humanize_identifier(node.attr))
    if isinstance(node, ast.Call):
        deck_card = _deck_count_card(node, values)
        if deck_card is not None:
            return f"{deck_card} copies owned"

        supply_card = _supply_count_card(node, values)
        if supply_card is not None:
            return _remaining_pile_label(supply_card)

        name = _call_name(node)
        if name == "len" and node.args:
            return _humanize_python_value(node.args[0], values)
        if name == "get_card" and node.args:
            return _humanize_python_value(node.args[0], values)
        if name == "get_card_cost" and len(node.args) >= 2:
            return f"{_humanize_python_value(node.args[1], values)} cost"
        if name == "any" and node.args and isinstance(node.args[0], ast.GeneratorExp):
            generator = node.args[0]
            if generator.generators:
                source = generator.generators[0].iter
                comparison = generator.elt
                if (
                    isinstance(source, ast.Attribute)
                    and source.attr == "in_play"
                    and isinstance(comparison, ast.Compare)
                    and len(comparison.comparators) == 1
                ):
                    return f"{_humanize_python_value(comparison.comparators[0], values)} is in play"
        arguments = ", ".join(_humanize_python_value(arg, values) for arg in node.args)
        return f"{_humanize_identifier(name)}({arguments})"
    if isinstance(node, ast.BinOp):
        operators = {
            ast.Add: "plus",
            ast.Sub: "minus",
            ast.Mult: "times",
            ast.Div: "divided by",
        }
        operator = operators.get(type(node.op), ast.unparse(node.op))
        return (
            f"{_humanize_python_value(node.left, values)} {operator} "
            f"{_humanize_python_value(node.right, values)}"
        )
    return ast.unparse(node)


def _humanize_python_condition(
    node: ast.AST,
    *,
    values: dict[str, object] | None = None,
) -> str:
    """Translate common hand-written predicates without executing them."""

    values = values or {}
    if isinstance(node, ast.BoolOp):
        joiner = " and " if isinstance(node.op, ast.And) else " or "
        return joiner.join(
            _humanize_python_condition(value, values=values) for value in node.values
        )
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"not ({_humanize_python_condition(node.operand, values=values)})"
    if (
        isinstance(node, ast.Call)
        and _call_name(node) == "cmp"
        and len(node.args) == 2
        and values.get("cmp") is not None
    ):
        comparison_type = next(
            (
                {
                    "<": ast.Lt,
                    "<=": ast.LtE,
                    ">": ast.Gt,
                    ">=": ast.GtE,
                    "==": ast.Eq,
                    "!=": ast.NotEq,
                }[symbol]
                for symbol, comparator in PriorityRule._OP_MAP.items()
                if comparator is values["cmp"]
            ),
            None,
        )
        if comparison_type is not None:
            return _humanize_python_condition(
                ast.Compare(
                    left=node.args[0],
                    ops=[comparison_type()],
                    comparators=[node.args[1]],
                ),
                values=values,
            )
    if isinstance(node, ast.Compare) and len(node.ops) == len(node.comparators) == 1:
        operator = _COMPARISON_LABELS.get(type(node.ops[0]), ast.unparse(node.ops[0]))
        right_node = node.comparators[0]
        left_card = _deck_count_card(node.left, values)
        try:
            right_value = _resolved_value(right_node, values)
        except (ValueError, TypeError):
            right_value = None

        if left_card is not None and isinstance(right_value, (int, float)):
            if isinstance(node.ops[0], ast.Eq) and right_value == 0:
                return f"You own no {left_card}"
            if isinstance(node.ops[0], ast.Lt) and right_value == 1:
                return f"You do not own {left_card}"
            if isinstance(node.ops[0], ast.Gt) and right_value == 0:
                return f"You own {left_card}"
            if isinstance(node.ops[0], ast.Lt):
                return f"You own fewer than {right_value} copies of {left_card}"
            if isinstance(node.ops[0], ast.LtE):
                noun = "copy" if right_value == 1 else "copies"
                return f"You own at most {right_value} {noun} of {left_card}"
            if isinstance(node.ops[0], ast.GtE):
                noun = "copy" if right_value == 1 else "copies"
                return f"You own at least {right_value} {noun} of {left_card}"
            if isinstance(node.ops[0], ast.Gt):
                noun = "copy" if right_value == 1 else "copies"
                return f"You own more than {right_value} {noun} of {left_card}"

        left = _humanize_python_value(node.left, values)
        right = _humanize_python_value(right_node, values)
        return f"{left}: {operator} {right}"
    if isinstance(node, ast.Call):
        return _humanize_python_value(node, values)
    return ast.unparse(node)


def _condition_detail(condition) -> str:
    source = _tagged_condition_source(condition)
    if source:
        return source

    source = _callable_source(condition)
    expression = _callable_expression(condition, source)
    if expression is not None:
        source = ast.unparse(expression)

    parameters = [
        f"{name} = {value!r}"
        for name, value in _closure_values(condition).items()
        if isinstance(value, (str, int, float, bool))
    ]
    if parameters:
        source = f"{source}\n\nConfigured values: {', '.join(parameters)}"
    return source or "Source unavailable"


_DECISION_HOOK_PREFIXES = ("choose_", "should_")


@dataclass(frozen=True)
class CustomBehavior:
    name: str
    description: str
    source: str
    instructions: DecisionInstructions | None


def _overridden_decision_hooks(strategy) -> list[CustomBehavior]:
    """Collect the most-derived implementation and explanation of each hook."""
    hooks = []
    seen = set()
    for klass in type(strategy).__mro__:
        if klass is EnhancedStrategy:
            break
        for name, func in vars(klass).items():
            if (
                name in seen
                or not name.startswith(_DECISION_HOOK_PREFIXES)
                or not inspect.isfunction(func)
            ):
                continue
            seen.add(name)
            doc = inspect.getdoc(func) or ""
            description = " ".join(doc.split("\n\n")[0].split())
            try:
                source = textwrap.dedent(inspect.getsource(func))
            except (OSError, TypeError):
                source = "Source unavailable"
            hooks.append(CustomBehavior(name, description, source, decision_instructions(strategy, name)))
    return hooks


def missing_decision_descriptions(strategy) -> list[str]:
    """Return custom hooks with neither explicit instructions nor a docstring."""
    return [
        hook.name for hook in _overridden_decision_hooks(strategy)
        if not hook.instructions and not hook.description
    ]


def _instructions_markup(instructions: DecisionInstructions) -> str:
    return (
        f'<p>{escape(instructions.introduction)}</p><ol class="decision-instructions">'
        + "".join(f"<li>{escape(step)}</li>" for step in instructions.steps)
        + "</ol>"
    )


def _custom_behavior_rows(strategy) -> str:
    rows = []
    for hook in _overridden_decision_hooks(strategy):
        if hook.instructions:
            kind = hook.name.removeprefix("choose_")
            if kind in {"gain", "action", "trash", "treasure"}:
                explanation = f'<a href="#instructions-{kind}">Read the {kind} instructions below.</a>'
            else:
                explanation = _instructions_markup(hook.instructions)
        else:
            explanation = escape(hook.description or "Readable instructions are missing. See the source for details.")
        rows.append(
            "<tr>"
            f'<td data-label="Hook"><span class="behavior-name">{escape(_humanize_identifier(hook.name))}</span></td>'
            f'<td data-label="What it does">{explanation}'
            '<details class="condition-detail">'
            '<summary><span class="condition">Source</span></summary>'
            f"<pre><code>{escape(hook.source)}</code></pre>"
            "</details></td>"
            "</tr>"
        )
    return "\n".join(rows)


def _condition_markup(condition) -> str:
    label = escape(_condition_label(condition))
    if condition is None:
        return f'<span class="condition condition-always">{label}</span>'
    source = _condition_detail(condition)
    return (
        '<details class="condition-detail">'
        f'<summary><span class="condition">{label}</span></summary>'
        f"<pre><code>{escape(source)}</code></pre>"
        "</details>"
    )


_PRIMARY_CARD_TYPES = (
    CardType.CURSE,
    CardType.VICTORY,
    CardType.TREASURE,
    CardType.NIGHT,
    CardType.ACTION,
)


_EXPANSION_LABELS = {
    "base_set": "Base",
    "treasures": "Base",
    "victory": "Base",
}

# The defining package is only a fallback. A few cards are implemented in the
# wrong package, and moving their modules would churn imports across the
# codebase, so the true expansion is pinned here instead.
_CARD_EXPANSION_OVERRIDES = {
    "Astrolabe": "Seaside",  # lives in dominion.cards.plunder
    "Collection": "Prosperity",  # lives in dominion.cards.allies
    "Fisherman": "Menagerie",  # lives in dominion.cards.plunder
    "Highwayman": "Allies",  # lives in dominion.cards.plunder
    "Mill": "Intrigue",  # lives in dominion.cards.hinterlands
    "Pilgrim": "Plunder",  # lives in dominion.cards.allies
    "Snowy Village": "Menagerie",  # lives in dominion.cards.promo
    "Taskmaster": "Plunder",  # lives in dominion.cards.allies
    "Trading Post": "Intrigue",  # lives in dominion.cards.seaside
    "Wandering Minstrel": "Dark Ages",  # lives in dominion.cards.hinterlands
    "Wealthy Village": "Plunder",  # lives in dominion.cards.allies
}


def card_expansion(name: str) -> str | None:
    """Return the expansion a registered card belongs to, or ``None`` if unknown.

    Card classes live in one package per expansion under ``dominion.cards``,
    so the defining module supplies the label unless the card is listed in
    ``_CARD_EXPANSION_OVERRIDES``.
    """

    try:
        card = get_card(name)
    except (KeyError, ValueError):
        return None
    override = _CARD_EXPANSION_OVERRIDES.get(card.name)
    if override is not None:
        return override
    parts = type(card).__module__.split(".")
    if len(parts) < 3 or parts[:2] != ["dominion", "cards"]:
        return None
    package = parts[2]
    return _EXPANSION_LABELS.get(package, package.replace("_", " ").title())


def _card_chip(name: str) -> str:
    """Render a card using the types from the canonical card registry."""

    try:
        card = get_card(name)
    except (KeyError, ValueError):
        return f'<span class="card-chip card-unknown">{escape(name)}</span>'

    primary = next(
        (card_type for card_type in _PRIMARY_CARD_TYPES if card_type in card.types),
        None,
    )
    primary_name = primary.value if primary is not None else "other"
    type_names = [card_type.value for card_type in card.types]
    modifier_types = [
        card_type
        for card_type in card.types
        if card_type is not primary
        and card_type
        in {
            CardType.ATTACK,
            CardType.REACTION,
            CardType.DURATION,
            CardType.RESERVE,
            CardType.TRAVELLER,
            CardType.LIAISON,
            CardType.OMEN,
            CardType.ACTION,
            CardType.TREASURE,
            CardType.VICTORY,
            CardType.CURSE,
            CardType.NIGHT,
        }
    ]
    markers = "".join(
        f'<span class="type-marker marker-{card_type.value}" title="{card_type.value.title()}" aria-hidden="true"></span>'
        for card_type in modifier_types
    )
    special = (
        f" card-{card.name.lower()}"
        if card.name in {"Copper", "Silver", "Gold", "Platinum"}
        else ""
    )
    type_label = ", ".join(value.title() for value in type_names) or "Card"
    return (
        f'<span class="card-chip type-{primary_name}{special}" '
        f'aria-label="{escape(card.name)}, {escape(type_label)} card">'
        f"<span>{escape(card.name)}</span>{markers}</span>"
    )


def _landscape_chip(name: str, kind: str) -> str:
    css_kind = {
        "Allies": "ally",
        "Prophecies": "prophecy",
    }.get(kind, kind.lower().rstrip("s").replace(" ", "-"))
    return f'<span class="landscape-chip landscape-{css_kind}">{escape(name)}</span>'


def _landscape_kind(name: str) -> str:
    """Bucket a bare landscape name so its chip is coloured like its kind."""

    for kind, registry in (
        ("Events", EVENT_TYPES),
        ("Projects", PROJECT_TYPES),
        ("Ways", WAY_TYPES),
        ("Landmarks", LANDMARK_TYPES),
        ("Allies", ALLY_TYPES),
    ):
        if name in registry:
            return kind
    return "Landscapes"


def _mixed_landscape_list(values: Iterable[str]) -> str:
    """Render landscapes of assorted kinds as one chip list."""

    items = list(values)
    if not items:
        return '<span class="empty">None</span>'
    return (
        '<span class="chip-list">'
        + "".join(_landscape_chip(value, _landscape_kind(value)) for value in items)
        + "</span>"
    )


def _typed_value_list(values: Iterable[str], kind: str) -> str:
    items = list(values)
    if not items:
        return '<span class="empty">None</span>'
    if kind == "Kingdom Cards":
        return (
            '<span class="chip-list">'
            + "".join(_card_chip(value) for value in items)
            + "</span>"
        )
    return (
        '<span class="chip-list">'
        + "".join(_landscape_chip(value, kind) for value in items)
        + "</span>"
    )


def _priority_target_chip(
    name: str,
    landscape_references: dict[str, list[str]] | None = None,
) -> str:
    if landscape_references:
        for kind in ("Events", "Projects", "Ways", "Landmarks", "Allies"):
            if name in landscape_references.get(kind, []):
                return _landscape_chip(name, kind)
    return _card_chip(name)


def _priority_rows(
    rules: Iterable[PriorityRule],
    *,
    landscape_references: dict[str, list[str]] | None = None,
    custom_policy: bool = False,
) -> str:
    rows = []
    for index, rule in enumerate(rules, 1):
        rows.append(
            "<tr>"
            f'<td data-label="Priority"><span class="priority-number">{index}</span></td>'
            f'<td data-label="Card">{_priority_target_chip(rule.card_name, landscape_references)}</td>'
            '<td data-label="Condition">'
            + (
                '<span class="condition">No list condition</span>'
                if custom_policy and rule.condition is None
                else _condition_markup(rule.condition)
            )
            + '</td>'
            "</tr>"
        )
    if not rows:
        return '<tr><td colspan="3" class="empty">None</td></tr>'
    return "\n".join(rows)


def _decision_priority_section(strategy, kind, title, icon, references=None) -> str:
    """Keep static lists subordinate to any Python decision override."""
    method = getattr(strategy, f"choose_{kind}")
    custom = getattr(method, "__func__", method) is not getattr(
        EnhancedStrategy, f"choose_{kind}"
    )
    rules = getattr(strategy, f"{kind}_priority", [])
    rows = _priority_rows(
        rules,
        landscape_references=references,
        custom_policy=custom,
    )
    card_heading = "Card or Event" if kind == "gain" else "Card"
    table = f"""
  <table class="priority-table">
    <thead><tr><th>#</th><th>{card_heading}</th><th>Condition</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>"""
    if custom:
        title = f"{title} Decisions"
        instructions = decision_instructions(strategy, f"choose_{kind}")
        explanation = (
            f'<div id="instructions-{kind}">{_instructions_markup(instructions)}</div>'
            if instructions else ""
        )
        content = explanation + (
            '<p class="section-note">Custom decision logic controls these choices. '
            'The static list alone does not describe the order or conditions used '
            'during play; it may supply references or fallback choices. '
            'See Custom Behaviors for the decision logic.</p>'
            '<details class="technical-details"><summary>Static list for implementation reference</summary>'
            '<p>A missing list condition does not mean this card is always chosen. '
            'The custom logic may limit, reorder, or skip it.</p>'
            f'{table}</details>'
        )
    else:
        title = f"{title} Priority"
        purchase_note = (
            'For purchases, the option must also be affordable. '
            if kind == "gain" else ""
        )
        gain_note = (
            '<p class="section-note">Shared gain logic can change the list choice: '
            'after playing Collection, it can favor an available Action over '
            'Silver or Copper; with Trail and Way of the Butterfly, it can '
            'choose Trail to gain a higher-priority card.</p>'
            if kind == "gain" else ""
        )
        content = (
            '<p class="section-note">Read from the top for each choice. '
            'The list selects the first available option whose condition passes. '
            f'{purchase_note}'
            '“Always” means no additional condition on that row; '
            'earlier eligible rows still take precedence within the list.</p>'
            f'{gain_note}'
            f'{table}'
        )
        if not rules:
            content = table.lstrip()
    return f"""<section class="section section-{kind}">
  <div class="section-heading"><span class="section-icon" aria-hidden="true">{icon}</span><h2>{title}</h2></div>
  {content}
</section>"""


def _way_rows(rules: Iterable[WayRule]) -> str:
    rows = []
    for index, rule in enumerate(rules, 1):
        rows.append(
            "<tr>"
            f'<td data-label="Priority"><span class="priority-number">{index}</span></td>'
            f'<td data-label="Card">{_card_chip(rule.card_name)}</td>'
            f'<td data-label="Way">{_landscape_chip(rule.way_name, "Ways")}</td>'
            f'<td data-label="Condition">{_condition_markup(rule.condition)}</td>'
            "</tr>"
        )
    if not rows:
        return '<tr><td colspan="4" class="empty">None</td></tr>'
    return "\n".join(rows)


def _reference_list(values: list[str], kind: str = "Kingdom Cards") -> str:
    return _typed_value_list(values, kind)


def _page_link_list(values: Iterable[PageLink]) -> str:
    links = list(values)
    if not links:
        return '<span class="empty">None</span>'
    return (
        '<span class="chip-list">'
        + "".join(
            f'<a class="board-chip" href="{escape(link.href)}">{escape(link.label)}</a>'
            for link in links
        )
        + "</span>"
    )


def _strategy_leaderboard_href(
    name: str,
    *,
    loader: StrategyLoader,
    prefix: str,
) -> str | None:
    """Return a catalog link only when a leaderboard name is registered."""

    display_name = loader.get_display_name(name)
    if display_name is None:
        return None
    filename = f"{strategy_slug(display_name)}.html"
    return f"{prefix.rstrip('/')}/{filename}" if prefix else filename


def _strategy_leaderboard_label(
    name: str,
    *,
    loader: StrategyLoader,
    prefix: str,
) -> str:
    href = _strategy_leaderboard_href(name, loader=loader, prefix=prefix)
    label = escape(name)
    if href is None:
        return label
    return f'<a href="{escape(href)}">{label}</a>'


def _leaderboard_sort_key(item: tuple[str, Mapping[str, Any]]) -> tuple[Any, ...]:
    name, stats = item
    return (
        -float(stats.get("win_rate", 0)),
        -int(stats.get("wins", 0)),
        int(stats.get("losses", 0)),
        name.casefold(),
    )


def render_strategy_leaderboard(
    results: Mapping[str, Mapping[str, Any]],
    *,
    strategy_link_prefix: str = "",
    index_href: str = "index.html",
    board_index_href: str | None = None,
    context_label: str = "a cross-board round robin",
    loader: StrategyLoader | None = None,
    saved_tournament: dict | None = None,
    results_notice: str = "",
) -> str:
    """Render tournament results as part of the strategy catalog experience."""

    from dominion.reporting.tournament_state import snapshot_markup

    loader = loader or StrategyLoader()
    ranked = sorted(results.items(), key=_leaderboard_sort_key)

    podium = ""
    if ranked:
        podium_cards = []
        for rank, (name, stats) in enumerate(ranked[:3], 1):
            podium_cards.append(
                f'<article class="podium-card podium-rank-{rank}">'
                f'<span class="podium-place">#{rank}</span>'
                f"<h2>{_strategy_leaderboard_label(name, loader=loader, prefix=strategy_link_prefix)}</h2>"
                f'<strong class="podium-rate">{float(stats.get("win_rate", 0)):.1f}%</strong>'
                f'<span class="muted">{int(stats.get("wins", 0))}-{int(stats.get("losses", 0))} record</span>'
                "</article>"
            )
        podium = f'<div class="podium">{"".join(podium_cards)}</div>'

    rows = []
    all_cards: set[str] = set()
    all_landscapes: set[str] = set()
    all_expansions: set[str] = set()
    for rank, (name, stats) in enumerate(ranked, 1):
        wins = int(stats.get("wins", 0))
        losses = int(stats.get("losses", 0))
        ties = int(stats.get("ties", 0))
        truncated = int(stats.get("truncated", 0))
        games = int(stats.get("games", wins + losses + ties + truncated))
        extra_record = (f"<br>{ties} ties; {truncated} capped"
                        if "ties" in stats or "truncated" in stats else "")
        win_rate = float(stats.get("win_rate", 0))
        cards = list(stats.get("cards", []) or [])
        landscapes = list(stats.get("landscapes", []) or [])
        expansions = sorted({
            expansion
            for expansion in (card_expansion(card) for card in cards)
            if expansion
        })
        all_cards.update(cards)
        all_landscapes.update(landscapes)
        all_expansions.update(expansions)
        description = escape(str(stats.get("description", "") or ""))
        description_markup = description or '<span class="empty">No description</span>'
        rows.append(
            '<tr class="leaderboard-row" '
            f'data-cards="{escape("|".join(cards))}" '
            f'data-landscapes="{escape("|".join(landscapes))}" '
            f'data-expansions="{escape("|".join(expansions))}" '
            f'data-win-rate="{win_rate:.1f}" data-record="{wins}-{losses}">'
            f'<td data-label="Rank"><span class="rank-badge">{rank}</span></td>'
            f"<td>{_strategy_leaderboard_label(name, loader=loader, prefix=strategy_link_prefix)}</td>"
            f'<td data-label="Description" class="leaderboard-description">{description_markup}</td>'
            f'<td data-label="Record"><strong>{wins}-{losses}</strong>{extra_record}</td>'
            f'<td data-label="Win rate"><div class="rate-value">{win_rate:.1f}%</div>'
            f'<div class="rate-track" aria-hidden="true"><span style="width: {max(0, min(100, win_rate)):.1f}%"></span></div></td>'
            f'<td data-label="Games">{games}</td>'
            f'<td data-label="Kingdom cards">{_typed_value_list(cards, "Kingdom Cards")}</td>'
            f'<td data-label="Landscapes">{_mixed_landscape_list(landscapes)}</td>'
            "</tr>"
        )

    if rows:
        standings = f"""
{_leaderboard_filters(all_cards, all_landscapes, all_expansions, total=len(rows))}
<div class="table-scroll">
  <table class="leaderboard-table" id="leaderboard-table">
    <thead><tr><th>#</th><th>Strategy</th><th>Description</th><th>Record</th><th>Win rate</th><th>Games</th><th>Kingdom cards used</th><th>Landscapes used</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</div>
<p class="empty-state" id="leaderboard-filter-empty" hidden>No strategies match those filters.</p>
{_LEADERBOARD_FILTER_SCRIPT}
"""
    else:
        standings = """
<div class="empty-state leaderboard-empty">
  <h2>No tournament results yet</h2>
  <p>Run <code>python compare_all_strategies.py</code> to simulate the registered strategies and populate this page.</p>
</div>
"""

    outcome_note = (
        '<p>Win rates count ties as half a win. Capped games are reported separately '
        'and earn no win share; all scheduled games remain in the denominator.</p>'
        if any("ties" in stats or "truncated" in stats for stats in results.values()) else ""
    )
    board_nav = (
        f'<a href="{escape(board_index_href)}">Board index</a>'
        if board_index_href
        else ""
    )
    body = f"""
<nav><a href="{escape(index_href)}">Strategy index</a>{board_nav}</nav>
<header class="hero leaderboard-hero">
  <p class="eyebrow">Tournament standings</p>
  <h1>Strategy Leaderboard</h1>
  <p class="hero-description">Ranked by simulated win rate. Results reflect <strong>{escape(context_label)}</strong>; compare strategies on the same board before drawing broad conclusions.</p>
</header>
{podium}
{outcome_note}
{f'<p class="empty-state" role="status">{escape(results_notice)}</p>' if results_notice else ''}
<section class="section">
  <div class="section-heading"><span class="section-icon" aria-hidden="true">#</span><h2>Full standings</h2></div>
  {standings}
</section>
{snapshot_markup(saved_tournament)}
"""
    return _page_shell(
        "Strategy Leaderboard",
        body,
        extra_styles=_LEADERBOARD_STYLES,
    )


def _strategy_source(loader: StrategyLoader, display_name: str) -> tuple[str, str]:
    factory = loader.strategies.get(display_name)
    if factory is None:
        factory = loader.strategies.get(display_name.lower())
    if factory is None:
        return "", ""

    source = inspect.getsourcefile(factory) or ""
    try:
        source = str(Path(source).resolve().relative_to(Path.cwd()))
    except ValueError:
        source = str(Path(source).resolve()) if source else ""
    return source, getattr(factory, "__name__", "")


def _strategy_tags(item: RenderedStrategy) -> list[str]:
    """Return conservative labels supported by the strategy's own metadata."""

    strategy = item.strategy
    searchable = f"{item.display_name} {getattr(strategy, 'description', '')}".lower()
    labels = []
    for needle, label in (
        ("big money", "Big Money"),
        ("engine", "Engine"),
        ("rush", "Rush"),
        ("slog", "Slog"),
        ("rebuild", "Rebuild"),
    ):
        if needle in searchable:
            labels.append(label)
    if getattr(strategy, "way_policy", None):
        labels.append("Way policy")
    return labels


def _audience_description(strategy: EnhancedStrategy) -> str:
    """Expand terse strategy-writing conventions in visible summaries."""

    description = getattr(strategy, "description", "") or "No description provided."
    replacements = (
        ("alt-VP", "alternate victory points"),
        (" VP", " victory points"),
        ("5T/4I", "five Torturers / four Inns"),
        ("actions>1", "more than one Action remains"),
    )
    for shorthand, expanded in replacements:
        description = description.replace(shorthand, expanded)
    return description


def _tags_markup(labels: Iterable[str]) -> str:
    values = list(dict.fromkeys(labels))
    if not values:
        return ""
    return (
        '<span class="tags">'
        + "".join(f'<span class="tag">{escape(label)}</span>' for label in values)
        + "</span>"
    )


_NON_SUPPLY_PILE_NAMES: set[str] | None = None
_AUXILIARY_PILE_NAMES: set[str] | None = None


def non_supply_pile_names() -> set[str]:
    """Names of piles that game setup creates outside the Supply.

    Spoils, Horses, Will-o'-Wisps, Madman and the like are gained through
    kingdom cards (Bandit Camp, Cavalry, Bard, Hermit) but are never kingdom
    piles themselves, so a strategy that names them is not asking for a
    board that lists them.
    """

    global _NON_SUPPLY_PILE_NAMES
    if _NON_SUPPLY_PILE_NAMES is None:
        names: set[str] = set()
        for card_name in get_all_card_names():
            try:
                card = get_card(card_name)
            except (KeyError, ValueError):
                continue
            names.update(card.get_additional_non_supply_piles())
            names.update(getattr(card, "nocturne_piles", {}))
            names.update(getattr(card, "nocturne_trash_piles", {}))
            if getattr(card, "uses_boons", False):
                names.add("Will-o'-Wisp")
        _NON_SUPPLY_PILE_NAMES = names
    return set(_NON_SUPPLY_PILE_NAMES)


def auxiliary_pile_names() -> set[str]:
    """Names of Supply piles that a kingdom card brings along at setup.

    Ruins (and each Ruins variant) arrive with Cultist, Marauder or Death
    Cart; Soldier, Fugitive, Disciple and Teacher arrive with Peasant. They
    sit in the Supply but are never kingdom piles, so a strategy that names
    one is asking for the parent card, which it already lists.
    """

    global _AUXILIARY_PILE_NAMES
    if _AUXILIARY_PILE_NAMES is None:
        names: set[str] = set()
        for card_name in get_all_card_names():
            try:
                card = get_card(card_name)
            except (KeyError, ValueError):
                continue
            names.update(card.get_additional_piles())
        if "Ruins" in names:
            names.update(RUIN_VARIANT_NAMES)
        _AUXILIARY_PILE_NAMES = names
    return set(_AUXILIARY_PILE_NAMES)


def collect_rendered_strategies(
    loader: StrategyLoader | None = None,
    *,
    names: Iterable[str] | None = None,
) -> list[RenderedStrategy]:
    """Instantiate registered strategies and collect metadata for rendering."""

    loader = loader or StrategyLoader()
    battle = StrategyBattle(log_frequency=0)
    display_names = list(names) if names is not None else loader.list_strategies()
    rendered = []

    excluded = non_supply_pile_names() | auxiliary_pile_names()
    for display_name in sorted(display_names):
        strategy = loader.get_strategy(display_name)
        if strategy is None:
            raise ValueError(f"Unknown strategy: {display_name}")

        resolved_name = loader.get_display_name(display_name) or display_name
        refs = battle._split_board_references(
            battle._extract_cards_from_strategy(strategy)
        )
        source_path, factory_name = _strategy_source(loader, resolved_name)
        rendered.append(
            RenderedStrategy(
                display_name=resolved_name,
                slug=strategy_slug(resolved_name),
                strategy=strategy,
                source_path=source_path,
                factory_name=factory_name,
                retirement=getattr(loader.get_strategy_factory(resolved_name), "retirement", None),
                references={
                    "Kingdom Cards": [
                        name for name in refs.kingdom_cards if name not in excluded
                    ],
                    "Events": refs.events,
                    "Projects": refs.projects,
                    "Ways": refs.ways,
                    "Landmarks": refs.landmarks,
                    "Allies": refs.allies,
                },
            )
        )

    return rendered


def _leaderboard_filters(
    cards: Iterable[str],
    landscapes: Iterable[str],
    expansions: Iterable[str],
    *,
    total: int,
) -> str:
    """Render the card and expansion filter panel shown above full standings.

    Cards and landscapes share one input: from a player's side "does anything
    here use Museum?" is the same question as "does anything here use
    Torturer?", and splitting them would only make the asker guess which box
    a name belongs in.
    """

    options = "".join(
        f'<option value="{escape(name)}"></option>'
        for name in sorted(set(cards) | set(landscapes))
    )
    toggles = "".join(
        f'<button type="button" class="expansion-toggle" data-expansion="{escape(expansion)}" '
        f'data-mode="any" aria-pressed="false">{escape(expansion)}</button>'
        for expansion in sorted(set(expansions))
    )
    expansion_block = (
        f"""
  <div class="filter-block">
    <span class="eyebrow">Filter by expansion</span>
    <div class="expansion-toggles">{toggles}</div>
    <p class="filter-hint muted">Click an expansion once to hide strategies that use it, again to show only strategies that do, and a third time to clear it.</p>
  </div>"""
        if toggles
        else ""
    )
    return f"""
<section class="leaderboard-filters" id="leaderboard-filters" aria-label="Filter standings">
  <div class="filter-block">
    <form class="filter-form" id="leaderboard-card-form">
      <label class="eyebrow" for="leaderboard-card-input">Filter by card or landscape</label>
      <div class="filter-controls">
        <input class="search filter-input" id="leaderboard-card-input" list="leaderboard-card-options" placeholder="Type a card or landscape, e.g. Torturer or Museum" autocomplete="off">
        <datalist id="leaderboard-card-options">{options}</datalist>
        <button type="submit" class="filter-button filter-button-with" data-mode="with">Show only strategies using it</button>
        <button type="button" class="filter-button" data-mode="without">Hide strategies using it</button>
      </div>
    </form>
  </div>{expansion_block}
  <div class="filter-block" id="leaderboard-active-wrapper" hidden>
    <span class="eyebrow">Active filters</span>
    <div class="chip-list" id="leaderboard-active-filters"></div>
  </div>
  <p class="filter-summary muted" id="leaderboard-filter-summary">Showing all {total} strategies.</p>
</section>
"""


_LEADERBOARD_FILTER_SCRIPT = """
<script>
(() => {
  const rows = Array.from(document.querySelectorAll('.leaderboard-row'));
  const summary = document.getElementById('leaderboard-filter-summary');
  const emptyNote = document.getElementById('leaderboard-filter-empty');
  const activeWrapper = document.getElementById('leaderboard-active-wrapper');
  const activeList = document.getElementById('leaderboard-active-filters');
  const podium = document.querySelector('.podium');
  const originalPodium = podium ? podium.innerHTML : '';
  const cardForm = document.getElementById('leaderboard-card-form');
  const cardInput = document.getElementById('leaderboard-card-input');
  const knownCards = Array.from(document.querySelectorAll('#leaderboard-card-options option')).map((option) => option.value);
  const expansionButtons = Array.from(document.querySelectorAll('.expansion-toggle'));
  const known = { card: knownCards, expansion: expansionButtons.map((button) => button.dataset.expansion) };

  const KINDS = ['card', 'expansion'];
  const MODES = ['without', 'with'];
  const state = {
    card: { with: new Set(), without: new Set() },
    expansion: { with: new Set(), without: new Set() },
  };

  const split = (value) => (value ? value.split('|') : []);
  const entries = rows.map((row) => ({
    row,
    // Cards and landscapes share the 'card' filter, so Museum and Torturer
    // are both answerable from the one input.
    card: new Set([...split(row.dataset.cards), ...split(row.dataset.landscapes)]),
    expansion: new Set(split(row.dataset.expansions)),
  }));

  const paramKey = (kind, mode) => (kind === 'card' ? mode : `${mode}-expansion`);
  const anyActive = () => KINDS.some((kind) => MODES.some((mode) => state[kind][mode].size > 0));
  const modeOf = (kind, name) => MODES.find((mode) => state[kind][mode].has(name)) || null;

  function matches(entry) {
    for (const kind of KINDS) {
      for (const name of state[kind].with) if (!entry[kind].has(name)) return false;
      for (const name of state[kind].without) if (entry[kind].has(name)) return false;
    }
    return true;
  }

  function add(kind, mode, name) {
    for (const other of MODES) state[kind][other].delete(name);
    state[kind][mode].add(name);
  }

  function remove(kind, name) {
    for (const mode of MODES) state[kind][mode].delete(name);
  }

  function clearAll() {
    for (const kind of KINDS) for (const mode of MODES) state[kind][mode].clear();
  }

  function readHash() {
    const params = new URLSearchParams(location.hash.replace(/^#/, ''));
    for (const kind of KINDS) {
      for (const mode of MODES) {
        // A hand-typed link says '#with=museum'; match it to 'Museum' rather
        // than silently filtering to nothing.
        state[kind][mode] = new Set(
          params.getAll(paramKey(kind, mode)).map((value) => canonical(kind, value)).filter(Boolean)
        );
      }
    }
  }

  function writeHash() {
    const params = new URLSearchParams();
    for (const kind of KINDS) {
      for (const mode of MODES) {
        for (const name of Array.from(state[kind][mode]).sort()) params.append(paramKey(kind, mode), name);
      }
    }
    const next = params.toString();
    if (next === location.hash.replace(/^#/, '')) return;
    try {
      history.replaceState(null, '', next ? `#${next}` : location.pathname + location.search);
    } catch (error) {
      location.hash = next;
    }
  }

  function escapeHtml(text) {
    const span = document.createElement('span');
    span.textContent = text;
    return span.innerHTML;
  }

  function podiumCard(entry, place) {
    return `<article class="podium-card podium-rank-${place}">` +
      `<span class="podium-place">#${place}</span>` +
      `<h2>${entry.row.children[1].innerHTML}</h2>` +
      `<strong class="podium-rate">${entry.row.dataset.winRate}%</strong>` +
      `<span class="muted">${entry.row.dataset.record} record</span>` +
      '</article>';
  }

  function activeChip(kind, mode, name) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `active-filter active-filter-${mode}`;
    button.title = 'Remove this filter';
    const kindLabel = kind === 'expansion' ? ' <span class="active-filter-kind">expansion</span>' : '';
    button.innerHTML = `<span class="active-filter-mode">${mode}</span> ${escapeHtml(name)}${kindLabel} <span aria-hidden="true">×</span>`;
    button.addEventListener('click', () => { remove(kind, name); apply(); });
    return button;
  }

  function apply() {
    const active = anyActive();
    const visible = [];
    for (const entry of entries) {
      const match = matches(entry);
      entry.row.hidden = !match;
      if (match) visible.push(entry);
    }
    emptyNote.hidden = visible.length !== 0;
    summary.textContent = active
      ? `Showing ${visible.length} of ${rows.length} strategies.`
      : `Showing all ${rows.length} strategies.`;
    if (podium) {
      podium.innerHTML = active
        ? visible.slice(0, 3).map((entry, index) => podiumCard(entry, index + 1)).join('')
        : originalPodium;
      podium.hidden = active && visible.length === 0;
    }
    for (const button of expansionButtons) {
      const mode = modeOf('expansion', button.dataset.expansion);
      button.dataset.mode = mode || 'any';
      button.setAttribute('aria-pressed', mode ? 'true' : 'false');
    }
    activeList.replaceChildren();
    for (const kind of KINDS) {
      for (const mode of MODES) {
        for (const name of Array.from(state[kind][mode]).sort()) activeList.appendChild(activeChip(kind, mode, name));
      }
    }
    if (active) {
      const clear = document.createElement('button');
      clear.type = 'button';
      clear.className = 'clear-filters';
      clear.textContent = 'Clear all';
      clear.addEventListener('click', () => { clearAll(); apply(); });
      activeList.appendChild(clear);
    }
    activeWrapper.hidden = !active;
    writeHash();
  }

  function canonical(kind, value) {
    const trimmed = value.trim();
    if (!trimmed) return null;
    const query = trimmed.toLowerCase();
    return known[kind].find((name) => name.toLowerCase() === query) || trimmed;
  }

  function addCard(mode) {
    const name = canonical('card', cardInput.value);
    if (!name) return;
    add('card', mode, name);
    cardInput.value = '';
    apply();
  }

  cardForm.addEventListener('submit', (event) => { event.preventDefault(); addCard('with'); });
  cardForm.querySelector('[data-mode="without"]').addEventListener('click', () => addCard('without'));

  for (const button of expansionButtons) {
    button.addEventListener('click', () => {
      const name = button.dataset.expansion;
      const mode = modeOf('expansion', name);
      if (mode === null) add('expansion', 'without', name);
      else if (mode === 'without') add('expansion', 'with', name);
      else remove('expansion', name);
      apply();
    });
  }

  window.addEventListener('hashchange', () => { readHash(); apply(); });
  readHash();
  apply();
})();
</script>
"""


_LEADERBOARD_STYLES = """
    .podium { align-items: stretch; display: grid; gap: 14px; grid-template-columns: repeat(3, 1fr); margin: 0 0 30px; }
    .podium-card {
      background: var(--surface-raised);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: 0 5px 16px rgb(64 48 28 / 5%);
      display: grid;
      gap: 7px;
      padding: 20px;
    }
    .podium-card h2 { font-size: 1.12rem; line-height: 1.2; }
    .podium-card h2 a { color: var(--text); text-decoration: none; }
    .podium-place { color: var(--muted); font-size: .72rem; font-weight: 850; letter-spacing: .08em; text-transform: uppercase; }
    .podium-rate { color: var(--accent-dark); font-family: Georgia, "Times New Roman", serif; font-size: 2rem; line-height: 1; }
    .podium-rank-1 { border-color: #b9932f; box-shadow: inset 0 4px 0 var(--treasure), var(--shadow); }
    .table-scroll { overflow-x: auto; padding-bottom: 4px; }
    .leaderboard-table { min-width: 1060px; }
    .leaderboard-table td:first-child { width: 54px; }
    .leaderboard-table td:nth-child(2) { font-weight: 800; min-width: 170px; }
    .leaderboard-description { color: #5d554a; font-size: .83rem; max-width: 300px; }
    .rank-badge { align-items: center; background: #eee8dc; border-radius: 50%; display: inline-flex; font-size: .76rem; font-weight: 850; height: 27px; justify-content: center; width: 27px; }
    .rate-value { font-variant-numeric: tabular-nums; font-weight: 850; }
    .rate-track { background: #e8e1d4; border-radius: 999px; height: 5px; margin-top: 5px; overflow: hidden; width: 76px; }
    .rate-track span { background: var(--accent); display: block; height: 100%; }
    .leaderboard-empty h2 { color: var(--text); font-size: 1.15rem; }
    .leaderboard-empty code { background: #ebe5d9; border-radius: 5px; color: var(--text); padding: 2px 5px; }
    .leaderboard-filters {
      background: var(--surface-raised);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: 0 5px 16px rgb(64 48 28 / 5%);
      display: grid;
      gap: 18px;
      margin-bottom: 18px;
      padding: 18px 20px;
    }
    .filter-block { display: grid; gap: 8px; }
    .filter-block .eyebrow { margin-bottom: 0; }
    .filter-controls { align-items: center; display: flex; flex-wrap: wrap; gap: 10px; }
    .filter-input.search { margin: 0; width: min(340px, 100%); }
    .filter-button, .expansion-toggle, .active-filter, .clear-filters {
      background: var(--surface);
      border: 1px solid var(--border-strong);
      border-radius: 999px;
      color: var(--text);
      cursor: pointer;
      font: inherit;
      font-size: .84rem;
      font-weight: 700;
      line-height: 1.2;
      padding: 8px 14px;
    }
    .filter-button:hover, .expansion-toggle:hover, .clear-filters:hover { border-color: var(--accent); color: var(--accent-dark); }
    .filter-button-with { border-color: var(--accent); color: var(--accent-dark); }
    .expansion-toggles { display: flex; flex-wrap: wrap; gap: 8px; }
    .expansion-toggle[data-mode="without"], .active-filter-without { background: #f6e3e1; border-color: var(--attack); color: #7d322c; }
    .expansion-toggle[data-mode="with"], .active-filter-with { background: #e4f0dc; border-color: #5f9a48; color: #2f5a22; }
    .expansion-toggle[data-mode="without"]::before { content: "✕ "; }
    .expansion-toggle[data-mode="with"]::before { content: "✓ "; }
    .filter-hint, .filter-summary { font-size: .82rem; margin: 0; }
    .active-filter { align-items: center; display: inline-flex; gap: 6px; }
    .active-filter-mode { font-size: .68rem; letter-spacing: .06em; text-transform: uppercase; }
    .active-filter-kind { color: var(--muted); font-weight: 500; }
    .clear-filters { background: transparent; border-style: dashed; }
    @media (max-width: 680px) {
      .podium { grid-template-columns: 1fr; }
    }
    @media print {
      .leaderboard-filters { display: none; }
    }
"""


def _page_shell(title: str, body: str, *, extra_styles: str = "") -> str:
    style_extension = f"\n{extra_styles}" if extra_styles else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
    :root {{
      color-scheme: light;
      --canvas: #f4f0e6;
      --surface: #fffdf8;
      --surface-raised: #ffffff;
      --border: #d9d0bd;
      --border-strong: #b7aa91;
      --text: #28231d;
      --muted: #72695d;
      --accent: #245f73;
      --accent-dark: #174555;
      --shadow: 0 12px 30px rgb(64 48 28 / 8%);
      --action: #f3ebdd;
      --treasure: #eadca9;
      --victory: #83b96c;
      --curse: #9270ac;
      --reaction: #5b8fc4;
      --attack: #b85d55;
      --duration: #de914a;
      --night: #45434a;
    }}
    * {{ box-sizing: border-box; }}
    [hidden] {{ display: none !important; }}
    body {{
      background:
        radial-gradient(circle at top left, rgb(232 198 90 / 12%), transparent 28rem),
        var(--canvas);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.5;
      margin: 0 auto;
      max-width: 1180px;
      min-height: 100vh;
      padding: 28px 28px 64px;
    }}
    a {{ color: var(--accent); text-decoration-thickness: 1px; text-underline-offset: 2px; }}
    a:hover {{ color: var(--accent-dark); }}
    h1, h2 {{ font-family: Georgia, "Times New Roman", serif; }}
    h1 {{ font-size: clamp(2.15rem, 5vw, 3.45rem); letter-spacing: -.035em; line-height: 1.05; margin: 0; }}
    h2 {{ font-size: 1.45rem; margin: 0; }}
    p {{ margin: .6rem 0; }}
    nav {{ align-items: center; display: flex; gap: 16px; margin-bottom: 18px; }}
    nav a, .back-link {{ font-size: .9rem; font-weight: 700; text-decoration: none; }}
    nav a::before, .back-link::before {{ content: "← "; }}
    .muted, .empty {{ color: var(--muted); }}
    .eyebrow {{ color: var(--accent); font-size: .72rem; font-weight: 800; letter-spacing: .14em; margin-bottom: 8px; text-transform: uppercase; }}
    .hero {{
      background: linear-gradient(135deg, rgb(255 255 255 / 92%), rgb(255 253 248 / 86%));
      border: 1px solid var(--border);
      border-radius: 18px;
      box-shadow: var(--shadow);
      margin-bottom: 26px;
      overflow: hidden;
      padding: clamp(24px, 5vw, 44px);
      position: relative;
    }}
    .hero::after {{
      background: linear-gradient(180deg, var(--treasure), #b98a27);
      content: "";
      inset: 0 0 0 auto;
      position: absolute;
      width: 6px;
    }}
    .hero-description {{ color: #51483e; font-size: 1.05rem; margin: 14px 0 0; max-width: 760px; }}
    .hero-links {{ align-items: center; display: flex; flex-wrap: wrap; gap: 10px 14px; margin-top: 20px; }}
    .hero-links strong {{ color: var(--muted); font-size: .76rem; letter-spacing: .06em; text-transform: uppercase; }}
    .section {{ margin-top: 30px; }}
    .section-heading {{ align-items: center; display: flex; gap: 10px; margin-bottom: 10px; }}
    .section-icon {{
      align-items: center;
      background: var(--section-color, var(--accent));
      border-radius: 9px;
      color: #fff;
      display: inline-flex;
      font-size: .9rem;
      font-weight: 900;
      height: 30px;
      justify-content: center;
      width: 30px;
    }}
    .section-gain {{ --section-color: #5f9251; }}
    .section-action {{ --section-color: #9b815a; }}
    .section-trash {{ --section-color: #a65b54; }}
    .section-treasure {{ --section-color: #bd8c24; }}
    .section-way {{ --section-color: #518ea6; }}
    .section-custom {{ --section-color: #7b6aa8; }}
    .section-note {{ color: var(--muted, #666); margin: 0 0 10px; }}
    .behavior-name {{ font-weight: 600; }}
    .meta {{
      display: grid;
      gap: 12px 24px;
      grid-template-columns: minmax(120px, max-content) 1fr;
      margin: 16px 0 0;
    }}
    .meta dt {{ color: var(--muted); font-size: .75rem; font-weight: 800; letter-spacing: .05em; text-transform: uppercase; }}
    .meta dd {{ margin: 0; min-width: 0; overflow-wrap: anywhere; }}
    .technical-details {{
      background: rgb(255 255 255 / 55%);
      border: 1px solid var(--border);
      border-radius: 12px;
      margin-top: 18px;
      padding: 0 16px;
    }}
    .technical-details > summary {{ color: var(--muted); cursor: pointer; font-size: .86rem; font-weight: 750; padding: 12px 0; }}
    .technical-details[open] > summary {{ border-bottom: 1px solid var(--border); }}
    .technical-details .meta {{ padding-bottom: 16px; }}
    table {{
      background: var(--surface-raised);
      border: 1px solid var(--border);
      border-collapse: separate;
      border-radius: 12px;
      border-spacing: 0;
      box-shadow: 0 4px 14px rgb(64 48 28 / 5%);
      margin: 0;
      overflow: hidden;
      width: 100%;
    }}
    th, td {{
      border-bottom: 1px solid #e8e1d4;
      padding: 11px 14px;
      text-align: left;
      vertical-align: middle;
    }}
    th {{ background: #eee8dc; color: #675d50; font-size: .71rem; letter-spacing: .07em; position: sticky; text-transform: uppercase; top: 0; }}
    tr:last-child td {{ border-bottom: 0; }}
    tbody tr:hover td, table tr:not(:first-child):hover td {{ background: #fffcf4; }}
    td:first-child {{ width: 68px; }}
    .priority-number {{
      align-items: center;
      background: #f3efe7;
      border: 1px solid #9d9384;
      border-radius: 50%;
      color: #5f574c;
      display: inline-flex;
      font-size: .78rem;
      font-weight: 800;
      height: 27px;
      justify-content: center;
      width: 27px;
    }}
    .chip-list {{ align-items: center; display: flex; flex-wrap: wrap; gap: 7px; }}
    .card-chip, .landscape-chip, .board-chip, .strategy-link-chip, .tag {{
      align-items: center;
      border: 1px solid rgb(48 41 31 / 22%);
      border-radius: 999px;
      color: #28231d;
      display: inline-flex;
      font-size: .8rem;
      font-weight: 750;
      gap: 5px;
      line-height: 1.1;
      min-height: 27px;
      padding: 5px 10px;
      text-decoration: none;
      white-space: nowrap;
    }}
    .card-chip.type-action {{ background: var(--action); }}
    .card-chip.type-treasure {{ background: var(--treasure); }}
    .card-chip.type-victory {{ background: var(--victory); }}
    .card-chip.type-curse {{ background: var(--curse); color: #fff; }}
    .card-chip.type-night {{ background: var(--night); color: #fff; }}
    .card-chip.type-other, .card-chip.card-unknown {{ background: #e9e4da; }}
    .card-chip.card-copper {{ background: #c88758; }}
    .card-chip.card-silver {{ background: #d7d9da; }}
    .card-chip.card-gold {{ background: #e7bd42; }}
    .card-chip.card-platinum {{
      background: linear-gradient(135deg, #f4f7f7, #c6d8dd 48%, #e5eef0);
      border-color: #91aeb5;
    }}
    .type-marker {{ border: 1px solid rgb(0 0 0 / 22%); border-radius: 50%; height: 8px; width: 8px; }}
    .marker-attack {{ background: var(--attack); }}
    .marker-reaction {{ background: var(--reaction); }}
    .marker-duration {{ background: var(--duration); }}
    .marker-action {{ background: var(--action); }}
    .marker-treasure {{ background: var(--treasure); }}
    .marker-victory {{ background: var(--victory); }}
    .marker-curse {{ background: var(--curse); }}
    .marker-night {{ background: var(--night); }}
    .marker-reserve, .marker-traveller {{ background: #b89563; }}
    .marker-liaison {{ background: #8a72a7; }}
    .marker-omen {{ background: #6a94a2; }}
    .landscape-chip {{ border-radius: 7px; }}
    .landscape-event {{ background: #dedbd3; }}
    .landscape-project {{ background: #e6a99f; }}
    .landscape-way {{ background: #9dc8d7; }}
    .landscape-landmark {{ background: #8caf72; }}
    .landscape-ally {{ background: #ddc99a; }}
    .landscape-trait {{ background: #c8b08c; }}
    .landscape-prophecy {{ background: #a8c9cf; }}
    .board-chip {{ background: #e8f0ef; border-color: #b4cbc7; color: #245f73; }}
    .board-chip::before {{ content: "▦"; font-size: .72rem; }}
    .strategy-link-chip {{ background: #f0eadc; border-color: #d6c7a9; color: #6b5327; }}
    .strategy-link-chip::before {{ content: "♟"; font-size: .72rem; }}
    .coin-badge {{
      align-items: center;
      background: var(--treasure);
      border: 2px solid #9d7620;
      border-radius: 50%;
      box-shadow: inset 0 0 0 2px rgb(255 255 255 / 38%);
      display: inline-flex;
      font-size: .78rem;
      font-weight: 900;
      height: 29px;
      justify-content: center;
      width: 29px;
    }}
    .condition {{
      background: #edf1f2;
      border: 1px solid #d3dfe1;
      border-radius: 999px;
      color: #334e57;
      display: inline-block;
      font-size: .79rem;
      font-weight: 650;
      line-height: 1.25;
      padding: 5px 9px;
    }}
    .condition-always {{ background: #f2efe9; border-color: #ded7ca; color: var(--muted); }}
    .condition-detail summary {{ cursor: pointer; list-style-position: outside; }}
    .condition-detail summary::marker {{ color: #8da1a7; font-size: .72rem; }}
    .condition-detail pre {{ margin: 7px 0 0; max-width: 720px; }}
    .condition-detail code {{ background: #282b2d; border-radius: 7px; color: #f3eee4; display: block; font-size: .73rem; overflow-wrap: anywhere; padding: 8px 10px; white-space: pre-wrap; }}
    .search {{
      background: var(--surface-raised);
      border: 1px solid var(--border-strong);
      border-radius: 999px;
      box-shadow: 0 3px 10px rgb(64 48 28 / 5%);
      color: var(--text);
      font: inherit;
      margin: 20px 0 22px;
      padding: 11px 16px;
      width: min(520px, 100%);
    }}
    .search:focus {{ border-color: var(--accent); outline: 3px solid rgb(36 95 115 / 15%); }}
    .catalog-grid {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(min(330px, 100%), 1fr)); }}
    .strategy-card, .board-card {{
      background: var(--surface-raised);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: 0 5px 16px rgb(64 48 28 / 5%);
      display: flex;
      flex-direction: column;
      gap: 12px;
      min-width: 0;
      padding: 20px;
      transition: border-color .15s ease, transform .15s ease, box-shadow .15s ease;
    }}
    .strategy-card:hover, .board-card:hover {{ border-color: var(--border-strong); box-shadow: var(--shadow); transform: translateY(-2px); }}
    .strategy-card h2, .board-card h2 {{ font-size: 1.22rem; line-height: 1.2; }}
    .strategy-card h2 a, .board-card h2 a {{ color: var(--text); text-decoration: none; }}
    .strategy-card p, .board-card p {{ color: #5d554a; font-size: .88rem; margin: 0; }}
    .card-footer {{ align-items: center; border-top: 1px solid #ece5d9; color: var(--muted); display: flex; flex-wrap: wrap; font-size: .75rem; gap: 8px 14px; margin-top: auto; padding-top: 12px; }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .tag {{ background: #f0ede6; border: 0; color: #655c50; font-size: .68rem; letter-spacing: .04em; min-height: 22px; padding: 4px 8px; text-transform: uppercase; }}
    .empty-state {{ background: rgb(255 255 255 / 55%); border: 1px dashed var(--border-strong); border-radius: 12px; color: var(--muted); padding: 18px; }}
    @media (max-width: 680px) {{
      body {{ padding: 18px 14px 44px; }}
      .hero {{ border-radius: 14px; }}
      .meta {{ grid-template-columns: 1fr; gap: 3px; }}
      .meta dd + dt {{ margin-top: 9px; }}
      .priority-table {{ background: transparent; border: 0; box-shadow: none; overflow: visible; }}
      .priority-table thead {{ clip: rect(0 0 0 0); clip-path: inset(50%); height: 1px; overflow: hidden; position: absolute; white-space: nowrap; width: 1px; }}
      .priority-table tbody, .priority-table tr, .priority-table td {{ display: block; width: 100%; }}
      .priority-table tr {{ background: var(--surface-raised); border: 1px solid var(--border); border-radius: 11px; box-shadow: 0 3px 10px rgb(64 48 28 / 5%); margin-bottom: 10px; overflow: hidden; padding: 9px 12px; }}
      .priority-table td {{ border: 0; padding: 6px 0 6px 92px; position: relative; }}
      .priority-table td::before {{ color: var(--muted); content: attr(data-label); font-size: .68rem; font-weight: 800; left: 0; letter-spacing: .05em; position: absolute; text-transform: uppercase; top: 9px; }}
      .priority-table td[colspan] {{ padding-left: 0; text-align: center; }}
      .priority-table td[colspan]::before {{ content: none; }}
    }}
    @media print {{
      body {{ background: #fff; max-width: none; padding: 0; }}
      .hero, table, .strategy-card, .board-card {{ box-shadow: none; }}
      .search, script {{ display: none; }}
      .condition-detail code {{ color: #000; background: #eee; }}
    }}{style_extension}
  </style>
</head>
<body>
{body}
</body>
</html>
"""


def _strategy_sections(strategy, references):
    custom_rows = _custom_behavior_rows(strategy)
    custom_section = (
        f"""
<section class="section section-custom">
  <div class="section-heading"><span class="section-icon" aria-hidden="true">ƒ</span><h2>Custom Behaviors</h2></div>
  <p class="section-note">Decision hooks this strategy overrides in Python. They can bypass or reinterpret the priority tables below.</p>
  <table class="priority-table">
    <thead><tr><th>Hook</th><th>What it does</th></tr></thead>
    <tbody>{custom_rows}</tbody>
  </table>
</section>
"""
        if custom_rows
        else ""
    )
    bounty_hunter_exile_rules = getattr(
        strategy, "bounty_hunter_exile_priority", []
    )
    bounty_hunter_exile_section = (
        f"""
<section class="section section-exile">
  <div class="section-heading"><span class="section-icon" aria-hidden="true">↗</span><h2>Bounty Hunter Exile Priority</h2></div>
  <table class="priority-table">
    <thead><tr><th>#</th><th>Card</th><th>Condition</th></tr></thead>
    <tbody>{_priority_rows(bounty_hunter_exile_rules)}</tbody>
  </table>
</section>
"""
        if bounty_hunter_exile_rules
        else ""
    )
    free_gains = ""
    if strategy.free_gain_priority is not None:
        free_gains = "\n" + _decision_priority_section(strategy, "free_gain", "Free Gain", "+")
    return f"""{custom_section}
{_decision_priority_section(strategy, "gain", "Gain", "↓", references)}{free_gains}
{_decision_priority_section(strategy, "action", "Action", "A")}{bounty_hunter_exile_section}
{_decision_priority_section(strategy, "trash", "Trash", "×")}
{_decision_priority_section(strategy, "treasure", "Treasure", "$")}

<section class="section section-way">
  <div class="section-heading"><span class="section-icon" aria-hidden="true">W</span><h2>Way Policy</h2></div>
  <table class="priority-table">
    <thead><tr><th>#</th><th>Card</th><th>Way</th><th>Condition</th></tr></thead>
    <tbody>{_way_rows(getattr(strategy, "way_policy", []) or [])}</tbody>
  </table>
</section>
"""


def _playoff_details(playoff) -> str:
    """Show selection scores separately from the independent money check."""
    rows = []
    for i, player in enumerate(playoff["standings"], 1):
        opponents = "".join(
            f'<li><strong>{match["share"]:.1%}</strong> against {escape(match["label"])}</li>'
            for match in player["opponents"]
        )
        note = "" if player["complete"] else " · Reached turn limit"
        rows.append(
            f'<tr><td>{i}</td><td><details><summary>{escape(player["label"])}{note}</summary>'
            f'<ol>{opponents}</ol></details></td><td>{player["money"]:.1%}</td>'
            f'<td>{player["mean"]:.1%}</td><td>{player["score"]:.1%}</td></tr>'
        )
    return (
        '<details class="technical-details"><summary>How the finalists ranked</summary>'
        '<p>Each finalist faced Big Money and the other finalists. The score gives equal '
        'weight to the overall average and the average of the two hardest matchups. '
        'Complete matches take priority, then players scoring at least 50% against Big Money. '
        'Expand a plan to see every matchup, hardest first.</p>'
        '<div style="overflow-x:auto"><table><thead><tr><th>Rank</th><th>Plan</th>'
        '<th>Big Money</th><th>Average</th><th>Score</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div>'
        '<p>These games selected the challenger. The independent check used fresh shuffles.</p></details>'
    )


def _refinement_details(record) -> str:
    """Show the actual variations and distinguish selection from validation."""
    report = record.get("refinement")
    if not report:
        return ""
    rows = []
    for stage in record["stages"]:
        if stage["stage"] not in ("Explore", "Develop"):
            continue
        for match in stage["matches"]:
            if stage["stage"] == "Explore":
                step = "Initial change"
            elif match["left"] in report["descendants"]:
                step = "Further change"
            else:
                step = "Retest"
            note = " · Reached turn limit" if match["capped"] else ""
            rows.append(
                f'<tr><td>{step}</td><td>{escape(match["left"])}</td>'
                f'<td>{escape(match["right"])}</td><td>{match["games"]}</td>'
                f'<td>{match["win_share"]:.1%}{note}</td></tr>'
            )
    leader = ""
    if report["descendants"]:
        leader = f'<p>Further changes started from this version. <strong>{escape(report["leader"])}</strong></p>'
    result = "The original finalists kept their places. No variation advanced."
    if report["advanced"]:
        outcome = ("won the final round" if record["challenger"] == report["advanced"]
                   else "reached the final round")
        result = f'This variation {outcome}. <strong>{escape(report["advanced"])}</strong>'
    return (
        '<details class="technical-details"><summary>How the search refined the finalists</summary>'
        f'<p>{result}</p>{leader}'
        '<p>Each variation played against the original deck with starting seats reversed. '
        'Retests and further changes used fresh shuffles. These games selected an extra '
        'finalist and are separate from validation.</p>'
        '<div style="overflow-x:auto"><table><thead><tr><th>Step</th><th>Variation</th>'
        '<th>Original deck</th><th>Games</th><th>Score</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div></details>'
    )


def _search_tactics(strategy) -> str:
    """Explain decisions that the recommended player's priority tables omit."""
    tips = []
    source = getattr(strategy, "balanced_gain_source", None)
    targets = getattr(strategy, "balanced_gain_targets", [])
    if source and targets:
        goals = ", ".join(f"{count} {name}" for name, count in targets)
        tips.append(
            f"Use {source} to work toward {goals}. Among available cards below "
            "target, gain the one with the lowest fraction of its target already owned."
        )
    for name in getattr(strategy, "protected_multipliers", []):
        tips.append(
            f"Play {name} first when only one other Action is available to multiply."
        )
    policies = getattr(strategy, "card_decision_policies", None) or {}
    if policies.get("sentry", {}).get("follow_trash_priority"):
        tips.append(
            "Use your trash priorities on each card Sentry reveals. Discard other "
            "Victory cards unless they are Actions. Keep everything else."
        )
    if policies.get("artisan", {}).get("keep_playable_draw"):
        tips.append(
            "With Actions left, keep draw in hand after playing Artisan. Otherwise "
            "put an Action that provides draw and Actions on top for next turn if possible."
        )
    if policies.get("butcher", {}).get("preserve_purchases"):
        tips.append(
            "With Butcher, add two Coffers, then compare each possible Province upgrade with "
            "buying Provinces normally. Subtract the Coffers spent and any trashed Treasure income. "
            "Only upgrade if projected points increase. Prefer the most points, then the most money left."
        )
    if policies.get("remodel", {}).get("preserve_purchases"):
        tips.append(
            "With Remodel, check whether upgrading a card to Province adds points after counting "
            "the purchases you can still afford. Otherwise use the normal Remodel priorities."
        )
    if policies.get("squire", {}).get("support_actions"):
        tips.append(
            "Choose Actions with Squire when another Action is in hand. Otherwise "
            "take Buys with one Buy and at least $6. When trashing Squire, "
            "choose an Attack in Action priority order."
        )
    if not tips:
        return ""
    return "<h2>How to play the deck</h2><ul>" + "".join(
        f"<li>{escape(tip)}</li>" for tip in tips
    ) + "</ul>"


def render_search_page(strategy, board, record) -> str:
    """Show the recommendation, including any reason for keeping the incumbent."""
    direct = record["validation"]
    low, high = direct["interval"]
    decision = "Adopt the challenger" if record["promoted"] else "Keep the incumbent"
    opponent = escape(record["incumbent_name"])
    discovery = ""
    if record.get("blind"):
        knowledge = (
            "The search could test reusable card hypotheses, including ideas from published guides. "
            if record.get("card_knowledge_version") else ""
        )
        discovery = (
            f"<p>The search skipped the strategy library. {knowledge}"
            "The final check measures performance against a money strategy. "
            "Other decks can pose a different challenge.</p>"
            f"<p><strong>Tested plan</strong> · {escape(record['challenger'])}</p>"
        )
    check = record.get("control")
    comparison = ""
    if check:
        comparison = (
            f'<p>Against {escape(check["opponent"])}, the incumbent scored '
            f'{check["original"]["win_share"]:.1%} and the challenger scored '
            f'{check["challenger"]["win_share"]:.1%} over {check["original"]["games"]:,} games each '
            f'({escape(check["status"])}).</p>'
        )
    settings = ""
    if params := strategy.strategy_parameters():
        settings = ('<details class="technical-details"><summary>Player settings</summary><dl class="meta">'
                    + "".join(f"<dt>{escape(key)}</dt><dd>{escape(str(value))}</dd>"
                              for key, value in params.items()) + "</dl></details>")
    title = f'{Path(record["board"]).stem.replace("_", " ").title()} recommendation'
    body = f"""
<nav><a href="strategy.py">Recommended player</a><a href="challenger.py">Challenger</a>
<a href="result.json">Match data</a></nav>
<header class="hero">
  <p class="eyebrow">{escape(title)} · {decision}</p>
  <h1>{escape(strategy.name)}</h1>
  {discovery}
  <p>The challenger scored {direct['win_share']:.1%} against {opponent} in {direct['games']:,} fresh
  games ({escape(direct["status"])}). The paired 95% interval was {low:.1%} to {high:.1%}.
  Ties count half. Games stopped at the turn limit count zero for both players.</p>
  {comparison}
  <p>{record["search_games"]:,} games went into selection. The rules below describe the recommended player.</p>
  {_refinement_details(record)}
  {_playoff_details(record["playoff"]) if record.get("playoff") else ""}
  {_typed_value_list(board.kingdom_cards, "Kingdom Cards")}
  {_search_tactics(strategy)}
  {settings}
</header>
"""
    references = {"Events": board.events, "Projects": board.projects, "Ways": board.ways,
                  "Landmarks": board.landmarks, "Allies": board.allies}
    return _page_shell(title, body + _strategy_sections(strategy, references))


def render_strategy_page(
    item: RenderedStrategy,
    *,
    index_href: str = "index.html",
    leaderboard_href: str | None = None,
) -> str:
    strategy = item.strategy
    display_name = (item.retirement.display_name if item.retirement else None) or item.display_name
    retirement_notice = ""
    if item.retirement:
        replacement_href = f"{strategy_slug(item.retirement.replacement)}.html"
        retirement_notice = (
            '  <p class="hero-description"><strong>Archived strategy.</strong> '
            f'{escape(item.retirement.reason)} Retained replacement: '
            f'<a href="{escape(replacement_href)}">{escape(item.retirement.replacement)}</a>. '
            '<a href="strategy-retirement-review.html">Read the evaluation evidence</a>. '
            'Available for explicit comparisons; excluded from default tournaments.</p>\n'
        )
    references = "".join(
        f"<dt>{escape(label)}</dt><dd>{_reference_list(values, label)}</dd>"
        for label, values in item.references.items()
    )
    leaderboard_nav = (
        f'<a href="{escape(leaderboard_href)}">Leaderboard</a>'
        if leaderboard_href
        else ""
    )
    guide_nav = "".join(
        f'<a href="{escape(guide.filename)}">{escape(guide.display_name)}</a>'
        for guide in CURATED_STRATEGY_GUIDES
        if item.slug in guide.strategy_slugs
        or guide.filename == f"{item.slug}-strategy-guide.html"
    )
    alternative_note = ""
    if item.slug in {"skulk-rebuild", "skulk-rebuild-improved"}:
        alternative_note = (
            '<p class="section-note"><strong>Stronger tested alternative:</strong> '
            '<a href="rebuild-rush.html">Rebuild Rush</a> uses fewer kingdom cards '
            'and performed better head-to-head in 400 games against this strategy '
            'on a Forager/Rebuild/Skulk supply with Estate starts. '
            'This does not establish superiority against other opponents or on other boards. '
            '<a href="strategy-retirement-and-rebuild-comparison.html">'
            'Read the comparison and its limits</a>.</p>'
        )
    body = f"""
<nav><a href="{escape(index_href)}">Strategy index</a>{leaderboard_nav}{guide_nav}</nav>
<header class="hero">
  <p class="eyebrow">Dominion strategy</p>
  <h1>{escape(display_name)}</h1>
{retirement_notice}  <p class="hero-description">{escape(_audience_description(strategy))}</p>
{_tags_markup(_strategy_tags(item))}{alternative_note}
  <div class="hero-links"><strong>Compatible boards</strong>{_page_link_list(item.compatible_boards)}</div>
  <details class="technical-details">
    <summary>Implementation details and referenced components</summary>
    <dl class="meta">
      <dt>Internal name</dt><dd>{escape(getattr(strategy, "name", ""))}</dd>
      <dt>Version</dt><dd>{escape(getattr(strategy, "version", ""))}</dd>
      <dt>Source</dt><dd>{escape(item.source_path or "Unknown")}</dd>
      <dt>Factory</dt><dd>{escape(item.factory_name or "Unknown")}</dd>
      {references}
    </dl>
  </details>
</header>
"""
    return _page_shell(f"{display_name} Strategy", body + _strategy_sections(strategy, item.references))


def _card_knowledge_html(guides):
    from dominion.analysis.card_knowledge import CARD_KNOWLEDGE
    from dominion.reporting.card_knowledge_review import BACKGROUND_GUIDES

    titles = {g.filename: g.display_name for g in guides}
    if not titles:
        return ""
    entries = []
    for idea in sorted(CARD_KNOWLEDGE, key=lambda item: item.card):
        evidence = escape(idea.evidence)
        if idea.guide and idea.guide in titles:
            evidence += f' <a href="{escape(idea.guide)}">Read the experiment</a>'
        entries.append(
            f"<details><summary>{escape(idea.card)} · {escape(idea.proposal)}</summary>"
            f"<p><strong>{escape(idea.confidence)} confidence.</strong> {evidence}</p></details>"
        )
    background = []
    for reason, names in BACKGROUND_GUIDES.items():
        links = [
            f'<li><a href="{escape(name)}">{escape(titles[name])}</a></li>'
            for name in names if name in titles
        ]
        if links:
            background.append(f"<h3>{escape(reason)}</h3><ul>{''.join(links)}</ul>")
    return (
        '<style>#card-knowledge details{padding:.7rem 0;border-top:1px solid var(--border)}'
        '#card-knowledge summary{cursor:pointer;font-weight:600}</style>'
        '<details id="card-knowledge" class="technical-details">'
        f'<summary>Card knowledge · {len(entries)} ideas used in strategy searches</summary>'
        '<p>These ideas adapt published strategies to other kingdoms. The evidence describes '
        'the original experiments. Each adaptation needs its own test.</p>'
        '<p>When the kingdom supports an idea, the search tests it alongside existing plans. '
        'Confidence describes the evidence and gives no scoring bonus.</p>'
        + "".join(entries)
        + '<details><summary>Why other guides have no separate candidate</summary>'
        + "".join(background) + "</details></details>"
    )


def render_strategy_index(
    items: list[RenderedStrategy],
    *,
    curated_guides: Iterable[CuratedStrategyGuide] = (),
    coverage_href: str | None = None,
    cards_href: str | None = None,
    board_index_href: str | None = None,
    leaderboard_href: str | None = None,
    home_href: str | None = None,
    archive_href: str | None = None,
) -> str:
    rows = []
    curated_guides = tuple(curated_guides)
    for guide in curated_guides:
        rows.append(
            '<article class="strategy-card strategy-row">'
            f'<h2><a href="{escape(guide.filename)}">{escape(guide.display_name)}</a></h2>'
            f"<p>{escape(guide.description)}</p>"
            f'{_tags_markup(["Curated guide"])}'
            f'<div class="chip-list">{"".join(_card_chip(card) for card in guide.kingdom_cards)}</div>'
            '<div class="card-footer">'
            f"<span>{len(guide.kingdom_cards)} referenced cards</span>"
            f"<span>{escape(guide.source_label)}</span>"
            "</div>"
            "</article>"
        )

    for item in items:
        strategy = item.strategy
        refs = item.references["Kingdom Cards"]
        rows.append(
            '<article class="strategy-card strategy-row">'
            f'<h2><a href="{escape(item.slug)}.html">{escape(item.display_name)}</a></h2>'
            f"<p>{escape(_audience_description(strategy))}</p>"
            f"{_tags_markup(_strategy_tags(item))}"
            f'<div class="chip-list">{"".join(_card_chip(card) for card in refs)}</div>'
            '<div class="card-footer">'
            f"<span>{len(refs)} referenced card{'s' if len(refs) != 1 else ''}</span>"
            f"<span>{len(item.compatible_boards)} compatible board{'s' if len(item.compatible_boards) != 1 else ''}</span>"
            "</div>"
            "</article>"
        )

    board_nav = (
        f'<a href="{escape(board_index_href)}">Board index</a>'
        if board_index_href
        else ""
    )
    leaderboard_nav = (
        f'<a href="{escape(leaderboard_href)}">Leaderboard</a>'
        if leaderboard_href
        else ""
    )
    coverage_nav = f'<a href="{escape(coverage_href)}">Optimal strategy coverage</a>' if coverage_href else ""
    home_nav = f'<a href="{escape(home_href)}">Home</a>' if home_href else ""
    archive_nav = f'<a href="{escape(archive_href)}">Archived strategies</a>' if archive_href else ""
    cards_nav = f'<a href="{escape(cards_href)}">Cards</a>' if cards_href else ""
    navigation = (
        f"<nav>{home_nav}{cards_nav}{board_nav}{leaderboard_nav}{coverage_nav}{archive_nav}</nav>"
        if home_nav or board_nav or leaderboard_nav or coverage_nav or archive_nav
        else ""
    )
    body = f"""
{navigation}
<header class="hero">
  <p class="eyebrow">Dominion simulator</p>
  <h1>Strategy Index</h1>
  <p class="hero-description">Browse registered strategies and curated board guides, their defining cards, and the boards they support.</p>
</header>
{_card_knowledge_html(curated_guides)}
<label for="strategy-search" class="eyebrow">Find a strategy</label><br>
<input class="search" id="strategy-search" type="search" placeholder="Search by name, description, card, or style">
<div class="catalog-grid" id="strategy-grid">
  {"".join(rows)}
</div>
<p class="empty-state" id="strategy-empty" hidden>No strategies match that search.</p>
<script>
const search = document.getElementById('strategy-search');
const rows = Array.from(document.querySelectorAll('.strategy-row'));
const empty = document.getElementById('strategy-empty');
search.addEventListener('input', () => {{
  const query = search.value.toLowerCase();
  let visible = 0;
  for (const row of rows) {{
    const match = row.innerText.toLowerCase().includes(query);
    row.hidden = !match;
    if (match) visible += 1;
  }}
  empty.hidden = visible !== 0;
}});
</script>
"""
    return _page_shell("Strategy Index", body)


def write_curated_strategy_guides(output_dir: Path) -> list[Path]:
    """Copy every packaged curated guide into a strategy output directory."""

    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for guide in CURATED_STRATEGY_GUIDES:
        source = CURATED_STRATEGY_GUIDES_DIRECTORY / guide.filename
        destination = output_dir / guide.filename
        copyfile(source, destination)
        written.append(destination)
    return written


def write_archived_strategy_pages(output_dir: Path, loader: StrategyLoader | None = None) -> list[Path]:
    """Preserve historical URLs without listing retired entrants as active strategies."""
    loader = loader or StrategyLoader()
    items = collect_rendered_strategies(loader, names=loader.list_retired_strategies())
    if not items:
        (output_dir / "archived-strategies.html").unlink(missing_ok=True)
        return []
    written = []
    links = []
    for item in items:
        path = output_dir / f"{item.slug}.html"
        path.write_text(render_strategy_page(item, leaderboard_href="leaderboard.html"), encoding="utf-8")
        written.append(path)
        label = item.retirement.display_name or item.display_name
        links.append(f'<li><a href="{escape(item.slug)}.html">{escape(label)}</a></li>')
    index = output_dir / "archived-strategies.html"
    index.write_text(_page_shell("Archived Strategies", (
        '<nav><a href="index.html">Active strategy index</a></nav>'
        '<h1>Archived Strategies</h1><p>Preserved for reproduction and explicit comparisons. '
        '<a href="strategy-retirement-review.html">Read the retirement review</a>.</p>'
        f'<ul>{"".join(links)}</ul>'
    )), encoding="utf-8")
    written.append(index)
    return written


def render_strategy_pages(
    output_dir: Path,
    *,
    names: Iterable[str] | None = None,
    loader: StrategyLoader | None = None,
) -> list[Path]:
    """Write strategy HTML pages and return created paths."""

    output_dir.mkdir(parents=True, exist_ok=True)

    loader = loader or StrategyLoader()
    items = collect_rendered_strategies(loader, names=names)
    written = write_curated_strategy_guides(output_dir)

    index_path = output_dir / "index.html"
    index_path.write_text(
        render_strategy_index(
            items, curated_guides=CURATED_STRATEGY_GUIDES,
            archive_href="archived-strategies.html" if names is None and loader.list_retired_strategies() else None,
        ),
        encoding="utf-8",
    )
    written.append(index_path)
    for item in items:
        path = output_dir / f"{item.slug}.html"
        path.write_text(render_strategy_page(item), encoding="utf-8")
        written.append(path)

    if names is None:
        written.extend(write_archived_strategy_pages(output_dir, loader))
    return written
