"""Declarative card capability metadata.

``CardStats`` covers cards whose contribution is printed as flat numbers
(+2 Actions, +3 Cards). Cards whose real contribution is computed inside
``play_effect`` — Magnate's per-Treasure draw, Bank's per-Treasure coins,
King's Court's triple play — read as all-zero stats, which left role
inference blind to exactly the cards strong engines are built around
(the Oslo board's winning Workers' Village/Magnate engine was
unsearchable partly because Magnate classified as a no-stat terminal).

This module layers a small hand-annotated override table on top of the
static stats and exposes one query point, :func:`capabilities_for`. The
table is deliberately incremental: any card absent from it falls back to
its printed stats, so annotating a card is only required when its stats
lie about what it does. ``draw`` and ``coins`` are *expected values per
play* for dynamic cards — coarse estimates are fine; they only need to
put the card in the right role bucket, not price it exactly.
"""

from dataclasses import dataclass
from typing import Optional

from dominion.cards.registry import get_card


@dataclass(frozen=True)
class CardCapabilities:
    """What one card contributes to a deck, dynamic effects included."""

    name: str
    cost: int
    actions: int
    draw: float   # expected cards drawn per play
    coins: float  # expected coins produced per play
    buys: int
    is_action: bool
    is_treasure: bool
    is_gainer: bool      # gains extra cards during play or on a play trigger
    is_multiplier: bool  # plays another Action card multiple times
    is_trasher: bool     # trashes cards from the player's own deck
    is_attack: bool
    # Only unrestricted, repeatable coin-limited gains. Remodel, Mine, etc.
    # still have is_gainer=True but cannot reliably feed an arbitrary pile.
    gain_limit: int | None = None
    scores_on_gain: str | None = None
    draws_per_victory: bool = False
    scores_deck_size: bool = False
    discounts: bool = False
    draw_per_treasure: bool = False
    coins_per_treasure: bool = False
    points_per_play: bool = False
    flexible_village: bool = False
    trash_for_villagers: bool = False
    gain_villager: bool = False
    gain_cheaper_card: bool = False
    # Can exchange a card in hand for a Province during the Action phase.
    province_upgrade: str | None = None


# Hand-annotated corrections for cards whose CardStats misrepresent their
# in-play contribution. Keys are the fields of CardCapabilities to override.
_OVERRIDES: dict[str, dict] = {
    # Dynamic draw.
    "Magnate": {"draw": 3.0},          # reveal hand, +1 Card per Treasure
    "Watchtower": {"draw": 2.0},       # draw until 6 cards in hand
    "Adventurer": {"draw": 2.0},       # dig for two Treasures
    "Jack of All Trades": {"draw": 1.0, "is_gainer": True},  # draw to 5, gain Silver
    # Dynamic coins.
    "Bank": {"coins": 3.0},            # $1 per Treasure in play, itself included
    # Multipliers.
    "Throne Room": {"is_multiplier": True},
    "King's Court": {"is_multiplier": True},
    # Gainers / remodelers.
    "Workshop": {"is_gainer": True},
    "Feast": {"is_gainer": True},
    "Bureaucrat": {"is_gainer": True},  # gains a Silver to the deck
    "Anvil": {"is_gainer": True},       # discard a Treasure, gain up to $4
    "Remodel": {"is_gainer": True, "is_trasher": True},
    "Expand": {"is_gainer": True, "is_trasher": True},
    "Mine": {"is_gainer": True, "is_trasher": True},
    # Pure trashers.
    "Chapel": {"is_trasher": True},
    # Menagerie / Guilds / Cornucopia 2E / Plunder (Black Cat and Livery board).
    "Journeyman": {"draw": 3.0},       # reveal until 3 non-named cards
    "Barge": {"draw": 3.0, "buys": 1}, # +3 Cards +1 Buy now or next turn
    "Cavalry": {"is_gainer": True},    # gains 2 Horses (each +2 Cards +1 Action)
    "Livery": {"is_gainer": True},     # Horse per $4+ gain this turn
    "Bounty Hunter": {"is_trasher": True},  # Exiles a card from hand (+$3)
    "Infirmary": {"is_trasher": True},      # cantrip trash
    # Port Moresby board (Daimyo / Swamp Shacks / Falconer / Quartermaster ...).
    "Swamp Shacks": {"draw": 2.0},          # +1 Card per 3 cards in play
    "Daimyo": {"is_multiplier": True},      # replays the next non-Command Action
    "Falconer": {"is_gainer": True},        # gains a <$5 card to hand
    "Sculptor": {"is_gainer": True},        # gains a <=$4 card to hand
    "Carpenter": {"is_gainer": True},       # gains a <=$4 card (+1 Action)
    "Messenger": {"is_gainer": True},       # on-gain: everyone gains a <=$4 card
    "Quartermaster": {"is_gainer": True},   # banks a <=$4 card every turn
    "Secluded Shrine": {"is_trasher": True},  # next Treasure gain: trash 2
    # Albuquerque board (Peasant / Chapel / Masquerade / Steward / Remake /
    # Bridge / Wandering Minstrel / Wharf / Cultist / King's Court).
    "Wharf": {"draw": 3.0, "buys": 1},      # +2 Cards +1 Buy now and next turn
    "Masquerade": {"is_trasher": True},     # +2 Cards, pass, then trash one
    "Steward": {"draw": 2.0, "is_trasher": True},  # +2 Cards / +$2 / trash 2
    "Remake": {"is_gainer": True, "is_trasher": True},  # trash 2, gain +$1 each
    "Bridge": {"is_gainer": False},         # +$1 +1 Buy, cards cost $1 less
    # Kolkata board.
    "Stables": {"draw": 3.0, "actions": 1},   # discard a Treasure: +3 Cards +1 Action
    "Artist": {"draw": 2.0},                  # +1 Card per singleton in play
    "Artificer": {"is_gainer": True},         # discard N, gain a $N card onto the deck
    "Armory": {"is_gainer": True},            # gains a <=$4 card onto the deck
    "Bandit Camp": {"is_gainer": True},       # village that gains a Spoils ($3 one-shot)
    "Research": {"is_trasher": True},         # trash from hand, set aside $1 per cost
    "Spice Merchant": {"is_trasher": True},   # trash a Treasure: +2 Cards +1 Action or +$2 +1 Buy
    # Bilbao board (Fool's Gold / Grotto / Shaman / Hermit / Wheelwright / Raider).
    "Fool's Gold": {"coins": 2.5},          # $1 first, $4 for each further copy
    "Raider": {"coins": 3.0},               # +$3 at the start of next turn
    "Shaman": {"is_trasher": True},         # cantrip +$1, may trash from hand
    "Hermit": {"is_gainer": True, "is_trasher": True},  # trash junk, gain <=$3
    "Wheelwright": {"is_gainer": True},     # discard to gain an Action
    "Grotto": {"draw": 2.0},                # sift: set aside up to 4, redraw next turn
}


# Keep the original features available for replaying pre-composition searches.
_PLAN_ROLES = {
    "Magnate": dict(draw_per_treasure=True),
    "Bank": dict(coins_per_treasure=True),
    "Monument": dict(points_per_play=True),
    "Squire": dict(flexible_village=True),
    "Recruiter": dict(trash_for_villagers=True),
    "Silk Merchant": dict(gain_villager=True),
    "Border Village": dict(gain_cheaper_card=True),
    "Haggler": dict(is_gainer=True, gain_cheaper_card=True),
    "Mastermind": dict(is_multiplier=True),
    "City Quarter": dict(draw=2.0),  # Heuristic for Action-heavy decks.
    "Ironworks": dict(is_gainer=True, gain_limit=4),
    "Workshop": dict(gain_limit=4),
    "Anvil": dict(gain_limit=4),
    "Artisan": dict(is_gainer=True, gain_limit=5),
    "Butcher": dict(is_gainer=True, is_trasher=True, coins=2, province_upgrade="butcher"),
    "Remodel": dict(province_upgrade="remodel"),
    "Candlestick Maker": dict(coins=1),
    "Armory": dict(gain_limit=4),
    "Sculptor": dict(gain_limit=4),
    "Engineer": dict(is_gainer=True, gain_limit=4),
    "Groundskeeper": dict(scores_on_gain="victory"),
    "Collection": dict(scores_on_gain="action"),
    "Gardens": dict(scores_deck_size=True),
    "Crossroads": dict(draws_per_victory=True),
    "Bridge": dict(discounts=True),
    "Highway": dict(discounts=True),
    "Hunting Party": dict(draw=2.0),
    "Sentry": dict(is_trasher=True),
    "Junk Dealer": dict(is_trasher=True),
    "Library": dict(draw=3.0),
}


def capabilities_for(name: str, *, classic: bool = False) -> Optional[CardCapabilities]:
    """Return the capabilities of ``name``, or ``None`` for unknown cards."""

    try:
        card = get_card(name)
    except (KeyError, ValueError):
        return None

    fields = {
        "name": card.name,
        "cost": card.cost.coins,
        "actions": card.stats.actions,
        "draw": float(card.stats.cards),
        "coins": float(card.stats.coins),
        "buys": card.stats.buys,
        "is_action": card.is_action,
        "is_treasure": card.is_treasure,
        "is_gainer": False,
        "is_multiplier": False,
        "is_trasher": False,
        "is_attack": card.is_attack,
    }
    fields.update(_OVERRIDES.get(card.name, {}))
    if not classic:
        fields.update(_PLAN_ROLES.get(card.name, {}))
    return CardCapabilities(**fields)


def kingdom_capabilities(kingdom_cards: list[str], *, classic: bool = False) -> dict[str, CardCapabilities]:
    """Capabilities for every resolvable kingdom card, keyed by canonical name.

    Boards may spell cards through registry aliases ("Wealthy village");
    keys are always ``CardCapabilities.name`` — the canonical registry
    spelling — so lookups by a capability object's ``name`` never miss.
    """

    out: dict[str, CardCapabilities] = {}
    for name in kingdom_cards:
        caps = capabilities_for(name, classic=classic)
        if caps is not None:
            out[caps.name] = caps
    return out
