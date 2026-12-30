"""Players for the Poor House and Hunting Grounds kingdom with Shelters.

One class covers trashing engines and Treasure decks. ``order`` lists purchase
priorities as (card, most copies to own); everything else is a play setting, so
one-field changes compare cleanly.
"""

from collections import Counter
from itertools import combinations

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule

VILLAGES = ("Necropolis", "Squire", "Ruined Village")
TERMINALS = {
    "Hunting Grounds", "Storeroom", "Count", "Graverobber", "Pillage", "Altar",
    "Poor House", "Death Cart",
}
WORTH = {
    "Province": 9, "Gold": 5.5, "Hunting Grounds": 6, "Altar": 5, "Count": 5,
    "Graverobber": 4.5, "Pillage": 4.5, "Death Cart": 3.5, "Forager": 3.5,
    "Storeroom": 2.5, "Silver": 2.5, "Squire": 2.5, "Poor House": 2, "Spoils": 3,
    "Necropolis": 1, "Duchy": 0, "Estate": -1, "Copper": 0, "Hovel": -2,
    "Overgrown Estate": -2,
}
# When Actions are plentiful, this is the order terminals resolve in. Poor
# House waits until the others have moved Treasures out of the hand.
SEQUENCE = (
    "Ruined Library", "Storeroom", "Death Cart", "Altar", "Graverobber",
    "Pillage", "Abandoned Mine", "Ruined Market", "Count", "Poor House", "Survivors",
)

DEFAULTS = dict(
    green_turn=0,        # first turn that buys a single Province
    green_left=8,        # or once this few Provinces remain
    double=False,        # or when two are affordable at once
    duchy=4,             # buy Duchies at this many Provinces left
    estate=2,
    slack=99,            # terminals allowed beyond villages
    copper_keep=7,       # Coppers to protect from trashing
    economy=6,           # coin sources Count must leave behind
    trash_silver=False,
    trash_squire=0,      # Pillages to seek by trashing Squires
    trash_necropolis=False,
    copper_first=False,  # Forager puts a Copper in the trash first
    count_trash=3,       # junk cards that make Count trash the hand
    cart_self=True,      # Death Cart may trash itself
    ruins_for_cart=True, # leave Ruins for Death Cart
    silver_until=0,      # last turn an idle Squire gains Silver
    upgrade_left=8,      # Graverobber turns $5 cards into Provinces at this many left
    w_storeroom=1.0, w_count=0.0, w_graverobber=4.0, w_altar=3.5,
    w_pillage=4.5, w_hunting=0.0, w_cart=0.0,
)


def _provinces_open(green_turn, green_left, duchy, double):
    """Allow Provinces from a set turn, late in the game, or two at a time."""

    def ready(state, player):
        return (
            state.turn_number >= green_turn
            or state.supply.get("Province", 0) <= max(green_left % 8, duchy)
            or double and player.buys >= 2 and player.coins >= 16
        )

    return ready


def _terminal_room(slack):
    """Limit terminals to ``slack`` more than the Squires and Necropolis."""

    def room(state, player):
        owned = Counter(c.name for c in player.all_cards())
        terminals = sum(owned[c] for c in TERMINALS)
        return terminals - owned["Squire"] - owned["Necropolis"] < slack

    return room


class PoorHouseShelters(EnhancedStrategy):
    def __init__(self, order, **params):
        super().__init__()
        unknown = set(params) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"Unknown settings: {sorted(unknown)}")
        self.order = [tuple(item) for item in order]
        self.p = DEFAULTS | params
        self.params = dict(order=self.order, **params)
        self.name = "Poor House Shelters"
        p = self.p
        self._count_plan = None
        green = _provinces_open(p["green_turn"], p["green_left"], p["duchy"], p["double"])
        self.gain_priority = [
            PriorityRule("Province", green),
            PriorityRule("Duchy", PriorityRule.provinces_left("<=", p["duchy"])),
            PriorityRule("Estate", PriorityRule.provinces_left("<=", p["estate"])),
        ]
        for card, cap in self.order:
            limit = PriorityRule.max_in_deck(card, cap)
            if card in TERMINALS and p["slack"] < 99:
                limit = PriorityRule.and_(limit, _terminal_room(p["slack"]))
            self.gain_priority.append(PriorityRule(card, limit))
        self.action_priority = [
            PriorityRule(c) for c in
            ("Hunting Grounds", *VILLAGES, "Forager", *SEQUENCE)
        ]
        self.trash_priority = [
            PriorityRule(c) for c in ("Overgrown Estate", "Hovel", "Ruins", "Copper")
        ]
        self.treasure_priority = [
            PriorityRule(c) for c in ("Gold", "Silver", "Copper", "Spoils")
        ]

    # -- Buying ---------------------------------------------------------
    @staticmethod
    def _lead(state, player):
        return player.get_victory_points() - max(
            p.get_victory_points() for p in state.players if p is not player
        )

    def _winning_buy(self, state, player, choices):
        """Finish the game this turn when the final score is already a win."""
        lead = self._lead(state, player)
        cards = {c.name: c for c in choices if c is not None}
        coins, buys = player.coins, player.buys
        provinces = state.supply.get("Province", 0)
        if "Province" in cards and provinces <= buys and 8 * provinces <= coins:
            if lead + 6 * provinces > 0:
                return cards["Province"]
        need = 3 - state.empty_piles
        piles = [
            (state.supply.get(n, 0) * c.cost.coins, state.supply.get(n, 0), n,
             {"Estate": 1, "Duchy": 3, "Curse": -1}.get(n, 0))
            for n, c in cards.items() if 0 < state.supply.get(n, 0) <= buys
        ]
        if need < 1 or len(piles) < need:
            return None
        for combo in combinations(piles, need):
            cost, copies = sum(x[0] for x in combo), sum(x[1] for x in combo)
            if cost > coins or copies > buys:
                continue
            gain = sum(x[1] * x[3] for x in combo)
            spare_buys, spare = buys - copies, coins - cost
            extra = 6 * min(spare_buys, spare // 8, provinces) if "Province" in cards else 0
            if lead + gain + extra > 0:
                if extra and lead + gain <= 0:
                    return cards["Province"]
                return cards[combo[0][2]]
        return None

    def choose_gain(self, state, player, choices):
        """End the game at once when these purchases win it. Otherwise follow the buy list."""
        if state.phase == "buy":
            win = self._winning_buy(state, player, choices)
            if win is not None:
                return win
        return super().choose_gain(state, player, choices)

    def _worth(self, state, player, card, owned):
        """Rough deck value of owning one more copy."""
        name = card.name
        if card.is_ruins:
            return -1.5
        value = WORTH.get(name, card.cost.coins)
        left = state.supply.get("Province", 0)
        if name == "Province":
            if left == 1 and self._lead(state, player) + 9 <= 0:
                return -20  # Taking the last Province would lose the game.
            return 14 if left <= self.p["upgrade_left"] else 1
        if name == "Duchy":
            return 6.5 if left <= self.p["duchy"] else 0.5
        if name == "Estate":
            return 2 if left <= self.p["estate"] else -1
        cap = dict(self.order).get(name, 0)
        if card.is_action or card.is_treasure:
            value += 2 if owned[name] < cap else -2 if cap else -1
        return value

    # -- Trashing -------------------------------------------------------
    def _trash_rank(self, state, player, card, owned):
        """Higher is trashed first. None protects the card."""
        p, name = self.p, card.name
        if name == "Overgrown Estate":
            return 12
        if name == "Hovel":
            return 11
        if card.is_ruins:
            return 6 if p["ruins_for_cart"] and owned["Death Cart"] else 9
        if name == "Copper" and owned["Copper"] > p["copper_keep"]:
            if p["copper_first"] and not any(c.name == "Copper" for c in state.trash):
                return 13
            return 8
        if name == "Curse":
            return 20
        if name == "Estate" and state.supply.get("Province", 0) > p["estate"] + 1:
            return 10
        if name == "Squire" and owned["Pillage"] < p["trash_squire"] and state.supply.get("Pillage", 0):
            return 7
        if name == "Silver" and p["trash_silver"]:
            return 5
        if name == "Necropolis" and p["trash_necropolis"] and owned["Squire"] >= 2:
            return 4
        return None

    def _best_trash(self, state, player, cards):
        owned = Counter(c.name for c in player.all_cards())
        ranked = [(self._trash_rank(state, player, c, owned), c) for c in cards]
        ranked = [x for x in ranked if x[0] is not None]
        return max(ranked, key=lambda x: x[0])[1] if ranked else None

    def choose_trash(self, state, player, choices):
        """Trash Shelters first, then Ruins and spare Coppers."""
        return self._best_trash(state, player, [c for c in choices if c is not None])

    def _least_useful(self, state, player, cards):
        owned = Counter(c.name for c in player.all_cards())
        return min(cards, key=lambda c: (self._worth(state, player, c, owned), c.name))

    def choose_card_to_trash_for_forager(self, state, player, choices):
        """Trash junk if there is any. Otherwise give up the least useful card."""
        return self._best_trash(state, player, choices) or self._least_useful(state, player, choices)

    # -- Playing Actions ------------------------------------------------
    def _values(self, state, player, actions):
        """Coins each terminal in hand is worth right now."""
        p, hand = self.p, player.hand
        treasures = sum(state.is_treasure(c) for c in hand)
        names = {c.name for c in actions}
        dead = sum(not state.is_treasure(c) and not state.is_action(c) for c in hand)
        ruins = [c for c in hand if c.is_ruins]
        out = {}
        for card in actions:
            n = card.name
            if n == "Poor House":
                penalty = 0 if "Storeroom" in names and player.actions > 1 else treasures
                out[n] = 4 - penalty
            elif n == "Storeroom":
                out[n] = p["w_storeroom"] + dead + 0.3 * treasures
            elif n == "Death Cart":
                out[n] = 5 + p["w_cart"] if ruins else 3.5 + p["w_cart"] if p["cart_self"] else 0
            elif n == "Count":
                plan = self._plan_count(state, player, card)
                out[n] = 5 if plan[1] == "trash" else 3 + p["w_count"]
            elif n == "Graverobber":
                best = self._graverobber_plan(state, player, [c for c in hand if c is not card])
                out[n] = 0 if best is None else 12 if best[0] >= 8 else p["w_graverobber"]
            elif n == "Altar":
                rest = [c for c in hand if c is not card]
                junk = self._best_trash(state, player, rest) if rest else None
                out[n] = p["w_altar"] + (junk is not None)
            elif n == "Pillage":
                out[n] = p["w_pillage"]
            elif n == "Hunting Grounds":
                # The last Action: only the Treasures it draws still count.
                pile = player.deck if len(player.deck) >= 4 else player.deck + player.discard
                money = sum(c.stats.coins for c in pile if state.is_treasure(c))
                out[n] = p["w_hunting"] + 4 * money / max(4, len(pile))
            else:
                out[n] = {"Abandoned Mine": 1, "Ruined Library": 0.8,
                          "Ruined Market": 0.1, "Survivors": 0.1}.get(n, 0)
        return out

    def _purchase_value(self, state, player, coins, buys, owned):
        """Value of spending these coins in priority order."""
        from dominion.cards.registry import get_card

        left = state.supply.get("Province", 0)
        green = (
            state.turn_number >= self.p["green_turn"]
            or left <= max(self.p["green_left"] % 8, self.p["duchy"])
            or self.p["double"] and buys >= 2 and coins >= 16
        )
        menu = [("Province", 99)] if green else []
        if left <= self.p["duchy"]:
            menu.append(("Duchy", 99))
        if left <= self.p["estate"]:
            menu.append(("Estate", 99))
        have, total = Counter(owned), 0
        menu += self.order
        for name, cap in menu:
            price = get_card(name).cost.coins
            stock = state.supply.get(name, 0)
            while buys and coins >= price and have[name] < cap and stock > 0:
                have[name] += 1
                stock -= 1
                buys -= 1
                coins -= price
                total += {"Province": 14, "Duchy": 5, "Estate": 1.5}.get(name, price + 0.5)
        return total + 0.01 * coins

    def _plan_turn(self, state, player, actions, squires, played_squire=False):
        """Best split of Squires once nothing in hand draws cards.

        Returns (value, Squires that should take +2 Actions, Foragers to play).
        """
        hand = player.hand
        owned = Counter(c.name for c in player.all_cards())
        terminals = [c for c in hand if state.is_action(c) and c.name not in VILLAGES
                     and c.name not in ("Forager", "Hunting Grounds")]
        values = self._values(state, player, terminals)
        worth = sorted((max(0, values[c.name]) for c in terminals), reverse=True)
        extra = sum(c.name == "Necropolis" for c in hand)
        foragers = sum(c.name == "Forager" for c in hand)
        yield_ = len({c.name for c in state.trash if state.is_treasure(c)})
        base = player.coins + sum(c.stats.coins for c in hand if state.is_treasure(c))
        unplayed = squires - played_squire
        best = None
        for used in range(squires + 1):
            # Every Squire still in hand costs an Action to play.
            left = actions + extra + 2 * used - unplayed
            if left < 0:
                continue
            count = min(left, len(worth))
            coins = base + unplayed + sum(worth[:count])
            for f in range(foragers + 1):
                value = self._purchase_value(
                    state, player, coins + f * yield_, player.buys + f + 2 * (squires - used), owned
                )
                key = (value, -f, used)
                if best is None or key > best:
                    best = key
        return best

    def choose_action(self, state, player, choices):
        """Draw with Hunting Grounds, trash with Forager, then play Squires and the terminals worth the most coins."""
        if not getattr(state, "_choosing_main_action_phase", False):
            return super().choose_action(state, player, choices)
        cards = [c for c in choices if c is not None]
        by_name = {c.name: c for c in cards}
        terminals = [c for c in cards if c.name not in VILLAGES and c.name != "Forager"]
        values = self._values(state, player, terminals)
        terminals = [c for c in terminals if values[c.name] > 0]
        forager = by_name.get("Forager")
        if forager is not None:
            rest = [c for c in player.hand if c is not forager]
            if rest and self._best_trash(state, player, rest) is None:
                # Trash something useful only when the extra Buy pays for it.
                plan = None
                if not any(c.name == "Hunting Grounds" for c in player.hand):
                    plan = self._plan_turn(
                        state, player, player.actions,
                        sum(c.name == "Squire" for c in player.hand),
                    )
                if not plan or not plan[1] or len(terminals) > 0 or "Squire" in by_name:
                    forager = None
        hunting = by_name.get("Hunting Grounds")
        if hunting is not None and player.actions >= 2:
            return hunting
        if len(terminals) >= player.actions and (hunting or len(terminals) > player.actions):
            for name in VILLAGES:
                if name in by_name:
                    return by_name[name]
        if forager is not None:
            return forager
        if "Squire" in by_name:
            return by_name["Squire"]
        if not terminals:
            return None
        picked = sorted(terminals, key=lambda c: -values[c.name])[: player.actions]
        if hunting in picked:
            return hunting
        return min(picked, key=lambda c: SEQUENCE.index(c.name) if c.name in SEQUENCE else 0)

    def choose_squire_option(self, state, player, options):
        """Take the Actions when Hunting Grounds or enough terminals are waiting in hand. Otherwise take the Buys, or Silver early if that setting is on."""
        hand = [c for c in player.hand if state.is_action(c)]
        hunting = sum(c.name == "Hunting Grounds" for c in hand)
        if hunting:
            # More terminals are likely to arrive, so keep Actions in reserve.
            return "actions" if player.actions < hunting + 2 else "buys"
        squires = 1 + sum(c.name == "Squire" for c in hand)
        plan = self._plan_turn(state, player, player.actions, squires, played_squire=True)
        if plan and plan[2] and any(c.name not in VILLAGES for c in hand):
            return "actions"
        if player.actions == 0 and any(c.name in ("Squire", "Forager") for c in hand):
            return "actions"
        if state.turn_number <= self.p["silver_until"]:
            return "silver"
        return "buys"

    def choose_attack_to_gain_from_squire(self, state, player, choices):
        """Gain Pillage, the only Attack in this kingdom."""
        return choices[0] if choices else None

    # -- Card decisions -------------------------------------------------
    def _hand_cost(self, state, player, card):
        """Coins lost this turn by discarding a card from hand."""
        poor = player.actions > 0 and any(c.name == "Poor House" for c in player.hand)
        if state.is_treasure(card):
            return max(0, card.stats.coins - (1 if poor else 0))
        if state.is_action(card):
            if card.name in VILLAGES or card.name == "Forager":
                return 1.5 if player.actions else 0
            return 3 if player.actions else 0
        return 0

    def choose_storeroom_first_discards(self, state, player, hand):
        """Discard cards that make at most $1 this turn."""
        return [c for c in hand if self._hand_cost(state, player, c) <= 1]

    def choose_storeroom_second_discards(self, state, player, hand):
        """Discard cards that make at most $1 this turn."""
        return [c for c in hand if self._hand_cost(state, player, c) <= 1]

    def _plan_count(self, state, player, count):
        """(first mode, second mode, card to topdeck or None)."""
        p = self.p
        hand = [c for c in player.hand if c is not count]
        owned = Counter(c.name for c in player.all_cards())
        junk = [c for c in hand if self._trash_rank(state, player, c, owned) is not None]
        keep = [c for c in hand if not any(c is j for j in junk)]
        # Coins that would remain in the deck after trashing this hand.
        coins = {"Copper": 1, "Silver": 2, "Gold": 3, "Spoils": 1, "Poor House": 3,
                 "Count": 3, "Squire": 1, "Forager": 1, "Storeroom": 2}
        left = sum(coins.get(n, 0) * k for n, k in owned.items())
        left -= sum(coins.get(c.name, 0) for c in junk)
        if len(junk) >= p["count_trash"] and len(keep) <= 1 and left >= p["economy"]:
            return "topdeck", "trash", keep[0] if keep else None
        provinces = state.supply.get("Province", 0)
        ready = player.coins + sum(c.stats.coins for c in hand if state.is_treasure(c))
        second = "coins"
        if provinces <= p["duchy"] and state.supply.get("Duchy", 0) and (ready >= 8 or ready + 3 < 5):
            second = "duchy"
        costs = sorted(self._hand_cost(state, player, c) for c in hand)
        discard = sum(costs[:2])
        stuck = [c for c in hand if state.is_action(c) and not player.actions
                 and c.name in TERMINALS]
        if stuck and discard > 0 or stuck and len(hand) < 2:
            return "topdeck", second, max(stuck, key=lambda c: c.cost.coins)
        if discard >= 2 and hand:
            low = min(hand, key=lambda c: (self._hand_cost(state, player, c), c.cost.coins))
            return "topdeck", second, low
        return "discard", second, None

    def choose_count_first_mode(self, state, player, options):
        """Discard two cards that cost nothing to lose. Otherwise put one card back on the deck."""
        self._count_plan = self._plan_count(state, player, None)
        return self._count_plan[0]

    def choose_count_second_mode(self, state, player, options):
        """Take $3, a late Duchy, or trash the hand when it is nearly all junk."""
        plan = self._count_plan
        return plan[1] if plan and plan[1] in options else "coins"

    def choose_card_to_topdeck_from_hand(self, state, player, choices, reason=None):
        """Put back an Action that cannot be played this turn, or the least useful card."""
        plan = self._count_plan
        if reason == "count" and plan and plan[2] in choices:
            return plan[2]
        # With only junk left, topdeck the piece that does the least harm.
        return max(choices, key=lambda c: (c.name == "Copper", c.cost.coins))

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        """Discard the cards that make the fewest coins this turn."""
        ordered = sorted(choices, key=lambda c: (self._hand_cost(state, player, c), c.cost.coins))
        return ordered[:count]

    def _graverobber_plan(self, state, player, hand):
        """(score, mode, card to trash, card to gain)."""
        owned = Counter(c.name for c in player.all_cards())
        plans = []
        for card in state.trash:
            if 3 <= card.cost.coins <= 6:
                plans.append((self._worth(state, player, card, owned) + 0.5, "gain_from_trash", None, card))
        supply = [c for _, c, _ in state._iter_gainable_supply_cards()]
        for card in hand:
            if not state.is_action(card):
                continue
            legal = [c for c in supply if c.cost.coins <= card.cost.coins + 3]
            gain = max(legal, key=lambda c: (self._worth(state, player, c, owned), c.name))
            score = self._worth(state, player, gain, owned) - self._worth(state, player, card, owned)
            if card.name == "Squire":
                score += 4 if state.supply.get("Pillage", 0) else 0
            if card.name == "Hunting Grounds":
                score += 3
            plans.append((score, "upgrade", card, gain))
        return max(plans, key=lambda x: x[0]) if plans else None

    def choose_graverobber_mode(self, state, player, options):
        """Compare every upgrade and every card in the trash, then take the better gain."""
        self._robber = self._graverobber_plan(state, player, player.hand)
        return self._robber[1] if self._robber else options[0]

    def choose_card_to_trash_for_graverobber(self, state, player, choices):
        """Prefer an upgrade to Province. Hunting Grounds also leaves a Duchy behind."""
        return self._robber[2] if self._robber else choices[0]

    def choose_card_to_gain_with_graverobber(self, state, player, choices, mode):
        """Gain the card chosen with the mode, usually a Province."""
        target = self._robber[3].name
        return next((c for c in choices if c.name == target), None)

    def choose_card_to_trash_for_altar(self, state, player, choices):
        """Trash junk first, then a Squire, Hunting Grounds or the least useful card."""
        owned = Counter(c.name for c in player.all_cards())
        best = self._best_trash(state, player, choices)
        if best is not None:
            return best

        def cost(card):
            bonus = 4 if card.name == "Squire" and state.supply.get("Pillage", 0) else 0
            bonus += 3 if card.name == "Hunting Grounds" else 0
            return self._worth(state, player, card, owned) - bonus

        return min(choices, key=lambda c: (cost(c), c.name))

    def choose_card_to_gain_with_altar(self, state, player, choices):
        """Gain the most useful card costing up to $5."""
        owned = Counter(c.name for c in player.all_cards())
        return max(choices, key=lambda c: (self._worth(state, player, c, owned), c.name))

    def choose_card_to_trash_for_death_cart(self, state, player, cart, actions):
        """Trash a Ruins, then a spare Action, then Death Cart itself."""
        ruins = [c for c in actions if c.is_ruins]
        if ruins:
            order = ["Survivors", "Ruined Village", "Ruined Market", "Abandoned Mine", "Ruined Library"]
            return min(ruins, key=lambda c: order.index(c.name) if c.name in order else 9)
        owned = Counter(c.name for c in player.all_cards())
        spare = [c for c in actions if self._trash_rank(state, player, c, owned) is not None]
        if spare:
            return spare[0]
        return cart if self.p["cart_self"] else None

    def choose_hunting_grounds_reward(self, state, player):
        """Take the Duchy while any remain, otherwise three Estates."""
        return "duchy" if state.supply.get("Duchy", 0) else "estates"

    def choose_treasure(self, state, player, choices):
        """Hold Spoils when they would not reach another price."""
        plain = [c for c in choices if c is not None and c.name != "Spoils"]
        if plain:
            return max(plain, key=lambda c: c.stats.coins)
        spoils = [c for c in choices if c is not None]
        if not spoils:
            return None
        coins = player.coins
        prices = [5, 6, 8, 16, 24] if player.buys > 1 else [5, 6, 8]
        reach = coins + 3 * len(spoils)
        if any(coins < price <= reach for price in prices):
            return spoils[0]
        return None


def create_poor_house_and_squire_engine() -> EnhancedStrategy:
    strategy = PoorHouseShelters(
        [
            ("Forager", 2),
            ("Hunting Grounds", 6),
            ("Poor House", 1),
            ("Squire", 8),
            ("Poor House", 7),
        ],
        green_turn=9,
        duchy=5,
        slack=3,
        copper_keep=0,
        copper_first=True,
        trash_squire=4,
        trash_necropolis=True,
        w_pillage=3.0,
        w_hunting=1.0,
    )
    strategy.name = "Poor House and Squire Engine"
    strategy.description = (
        "Trash every Copper and Shelter with two Foragers, draw with Hunting Grounds, "
        "and pay with Poor Houses. Squires supply the Actions and Buys. "
        "Start buying Provinces on turn 9."
    )
    return strategy


def create_graverobber_and_hunting_grounds() -> EnhancedStrategy:
    strategy = PoorHouseShelters(
        [
            ("Hunting Grounds", 2),
            ("Gold", 2),
            ("Graverobber", 3),
            ("Gold", 99),
            ("Pillage", 1),
            ("Silver", 99),
        ]
    )
    strategy.name = "Graverobber and Hunting Grounds"
    strategy.description = (
        "Buy Treasures, two Hunting Grounds and three Graverobbers. Graverobber trashes "
        "Hunting Grounds for a Province and a Duchy, or a $5 Action for a Province."
    )
    return strategy


def create_pillage_and_gold() -> EnhancedStrategy:
    strategy = PoorHouseShelters(
        [("Hunting Grounds", 1), ("Gold", 99), ("Pillage", 2), ("Silver", 99)]
    )
    strategy.name = "Pillage and Gold"
    strategy.description = (
        "Buy one Hunting Grounds, then Gold, Pillage and Silver. Replace each Pillage "
        "after it trashes itself, and spend Spoils when they reach a better purchase."
    )
    return strategy
