"""Race to Provinces with Supplies, cheap Wayfarer draw and a single Displace."""

from collections import Counter

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule


def _menu(cards):
    return {c.name: c for c in cards if c}


def _pick(menu, *names):
    return next((menu[n] for n in names if n in menu), None)


def _cash(player):
    return player.coins + sum(c.stats.coins for c in player.hand if c.is_treasure)


class BountyHunterDisplace(EnhancedStrategy):
    """Use Way of the Sheep to turn a missed upgrade into a purchase."""

    parameter_limits = dict(golds=8, duchies=8, estates=8, supplies=10, wayfarers=10)

    def __init__(
        self,
        *,
        golds=3,
        duchies=4,
        estates=2,
        supplies=2,
        wayfarers=1,
        camel=True,
        upgrade=True,
        gamble=(4, 7),
        horse_money=True,
    ):
        super().__init__()
        self.name = "Bounty Hunter and Displace"
        self.description = (
            "Open Bounty Hunter and Supplies. Buy a discounted Wayfarer and "
            "use Camel Train to bring back an extra Gold. Add one Displace "
            "for Province upgrades and finish with Duchies."
        )
        self.params = dict(
            golds=golds,
            duchies=duchies,
            estates=estates,
            supplies=supplies,
            wayfarers=wayfarers,
            camel=camel,
            upgrade=upgrade,
            gamble=gamble,
            horse_money=horse_money,
        )
        self.landscapes = ["Way of the Sheep", "Gamble"]
        self.gain_priority = [
            PriorityRule(n)
            for n in (
                "Province",
                "Duchy",
                "Estate",
                "Bounty Hunter",
                "Gold",
                "Wayfarer",
                "Displace",
                "Supplies",
                "Camel Train",
                "Silver",
            )
        ]
        self.action_priority = [
            PriorityRule(n)
            for n in (
                "Horse",
                "Bounty Hunter",
                "Displace",
                "Wayfarer",
                "Camel Train",
            )
        ]

    def choose_gain(self, state, player, choices):
        """Buy points first. Build around live copies, excluding cards still in Exile."""
        options = _menu(choices)
        left = state.supply.get("Province", 8)
        if "Province" in options:
            return options["Province"]
        if (
            "Gamble" in options
            and player.coins in self.params["gamble"]
            and player.turns_taken >= 6
            and "Gamble" not in player.bought_this_turn
            and not any(c.name == "Supplies" for c in player.in_play)
        ):
            return options["Gamble"]
        if left <= self.params["duchies"] and "Duchy" in options:
            return options["Duchy"]
        if left <= self.params["estates"] and "Estate" in options:
            return options["Estate"]

        live = Counter(c.name for c in player.all_cards() if c not in player.exile)
        ready = live["Gold"] + live["Wayfarer"] > 0
        targets = [
            ("Bounty Hunter", 1),
            ("Gold", self.params["golds"]),
            ("Wayfarer", self.params["wayfarers"]),
            ("Displace", int(ready and self.params["upgrade"])),
            ("Gold", 99),
            ("Supplies", min(1, self.params["supplies"])),
            ("Camel Train", int(self.params["camel"])),
            ("Supplies", self.params["supplies"]),
            ("Silver", 6),
        ]
        for name, count in targets:
            if name in options and live[name] < count:
                return options[name]
        return None

    def should_discard_exiled_copies(self, state, player, card):
        """Recover the stored Gold. Keep points off the shuffle."""
        return not card.is_victory and card.name != "Copper"

    def should_gain_silver_for_wayfarer(self, state, player):
        """Gain Silver with Wayfarer until you own six Silvers."""
        return player.count("Silver") < 6

    def choose_bounty_hunter_exile(self, state, player, choices):
        """Prioritize a new name. Exile a useful card only if the bonus reaches $8."""
        hand = _menu(choices)
        exiled = {c.name for c in player.exile}
        fresh = {name: card for name, card in hand.items() if name not in exiled}
        junk = ("Province", "Duchy", "Estate", "Copper")
        choice = _pick(fresh, *junk)
        if choice:
            return choice
        for name in ("Camel Train", "Supplies", "Silver", "Wayfarer", "Displace"):
            if name in fresh and 5 <= _cash(player) - fresh[name].stats.coins < 8:
                return fresh[name]
        return _pick(hand, *junk)

    def choose_displace_exile(self, state, player, choices):
        """Trade an Action before spending Gold. Check Wayfarer's current cost."""
        hand = _menu(choices)
        if "Wayfarer" in hand and state.get_card_cost(player, hand["Wayfarer"]) < 6:
            del hand["Wayfarer"]
        return _pick(
            hand,
            "Wayfarer",
            "Animal Fair",
            "Gold",
            "Province",
            "Duchy",
            "Camel Train",
            "Horse",
            "Silver",
            "Bounty Hunter",
        )

    def choose_free_gain(self, state, player, choices, context):
        """Gain Province or late Duchy without spending the turn's Buy."""
        if context.source != "Displace":
            return super().choose_free_gain(state, player, choices, context)
        options = _menu(choices)
        if "Province" in options:
            return options["Province"]
        if state.supply.get("Province", 8) <= 5 and "Duchy" in options:
            return options["Duchy"]
        return _pick(options, "Gold", "Silver", "Supplies", "Estate")

    def _hunter_target(self, state, player, hunter):
        hand = [c for c in player.hand if c is not hunter]
        target = self.choose_bounty_hunter_exile(state, player, hand)
        if target and any(c.name == target.name for c in player.exile):
            if not target.is_victory:
                return None
            if not any(c.is_action for c in hand) and 3 <= _cash(player) <= 7:
                return None
        return target

    def _use_displace(self, state, player, displace):
        hand = [c for c in player.hand if c is not displace]
        target = self.choose_displace_exile(state, player, hand)
        if not target:
            return False
        cost = state.get_card_cost(player, target)
        cash = _cash(player)
        left = state.supply.get("Province", 8)
        if cost >= 6 and target.name != "Province":
            # Sheep buys a Province at $6 or $7 without giving up the Gold.
            return target.name != "Gold" or cash not in (6, 7) or left <= 3
        return cost >= 3 and cash not in (3, 4, 6, 7)

    def choose_action(self, state, player, choices):
        """Play Horses, collect Bounty Hunter bonuses and check Displace before Wayfarer."""
        actions = _menu(choices)
        if "Horse" in actions:
            return actions["Horse"]
        hunter = actions.get("Bounty Hunter")
        displace = actions.get("Displace")
        if hunter:
            target = self._hunter_target(state, player, hunter)
            if target and not (target.name == "Wayfarer" and displace):
                return hunter
        if displace and self._use_displace(state, player, displace):
            return displace
        return _pick(actions, "Wayfarer", "Displace", "Camel Train", "Bounty Hunter")

    def choose_way(self, state, player, card, ways):
        """Take $2 for Camel Train, spent Bounty Hunters and awkward terminal Actions."""
        if state.phase == "buy":
            # Gamble cannot turn newly drawn Treasures into spending money.
            sheep = card.name not in ("Animal Fair", "Paddock")
        elif card.name == "Horse":
            # Secure $8 without stranding another Action. The Horse stays in play.
            sheep = (
                self.params["horse_money"]
                and _cash(player) in (6, 7)
                and sum(c.is_action for c in player.hand) == 1
            )
        elif card.name == "Bounty Hunter":
            sheep = not self._hunter_target(state, player, card)
        elif card.name == "Displace":
            sheep = not self._use_displace(state, player, card)
        elif card.name == "Wayfarer":
            sheep = _cash(player) >= 6 and player.actions == 1
        else:
            sheep = card.name == "Camel Train"
        if sheep:
            return next((w for w in ways if w and w.name == "Way of the Sheep"), None)
        return None


def create_bounty_hunter_displace() -> EnhancedStrategy:
    return BountyHunterDisplace()
