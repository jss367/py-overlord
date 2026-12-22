"""Build a draw engine with Sentry, Laboratory and multiple Artisans."""

from collections import Counter

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule


class SentryArtisan(EnhancedStrategy):
    """Use the first Artisans for draw and later ones for multiple Duchies."""

    parameter_limits = dict(
        sentries=4, thrones=5, candles=3, artisans=5, smithies=3,
        score_labs=10, score_provinces=8, gain_labs=10, gain_provinces=8,
        duchies=8, estates=8, keep_estates=8, treasure_floor=12,
        gold_below=16, silver_below=16, throne_at=10,
    )

    def strategy_parameters(self):
        return {key: getattr(self, key) for key in (*self.parameter_limits, "throne_target", "adapt_to_split")}

    def __init__(
        self, *, sentries=2, thrones=2, candles=1, artisans=3, smithies=0,
        score_labs=7, score_provinces=4, gain_labs=9, gain_provinces=1,
        duchies=3, estates=1, keep_estates=4, treasure_floor=6, gold_below=8,
        silver_below=9, throne_target="Laboratory", throne_at=4, adapt_to_split=False,
    ):
        super().__init__()
        self.name = "Sentry Artisan"
        self.description = (
            "Thin with two Sentries. Add Artisans as Laboratory count grows, "
            "double draw with Throne Room and use Artisan to gain Duchies late."
        )
        self.sentries = sentries
        self.thrones = thrones
        self.candles = candles
        self.artisans = artisans
        self.smithies = smithies
        self.score_labs = score_labs
        self.score_provinces = score_provinces
        self.gain_labs = gain_labs
        self.gain_provinces = gain_provinces
        self.duchies = duchies
        self.estates = estates
        self.keep_estates = keep_estates
        self.treasure_floor = treasure_floor
        self.gold_below = gold_below
        self.silver_below = silver_below
        self.throne_target = throne_target
        self.throne_at = throne_at
        self.adapt_to_split = adapt_to_split
        actions = ["Throne Room", "Sentry", "Laboratory", "Candlestick Maker", "Artisan"]
        if smithies:
            actions.append("Smithy")
        self.action_priority = [PriorityRule(name) for name in actions]
        self.treasure_priority = [PriorityRule(name) for name in ("Gold", "Silver", "Copper")]
        self.gain_priority = [
            PriorityRule(name)
            for name in ("Province", "Duchy", "Estate", *actions, "Gold", "Silver")
        ]

    @staticmethod
    def _pick(choices, order):
        menu = {c.name: c for c in choices if c is not None}
        return next((menu[name] for name in order if name in menu), None)

    def choose_action(self, state, player, choices):
        """Lead with Throne Room. Double draw before spending the last Action."""
        if getattr(state, "_choosing_main_action_phase", False):
            return super().choose_action(state, player, choices)
        targets = [c.name for c in choices if c and c.name != "Throne Room"]
        order = []
        if len(targets) >= 2 and ("Laboratory" in targets or "Sentry" in targets):
            order.append("Throne Room")
        order.extend([self.throne_target, "Laboratory", "Sentry", "Smithy",
                      "Candlestick Maker", "Artisan"])
        return self._pick(choices, order)

    def choose_sentry_disposition(self, state, player, card, revealed):
        """Discard late Estates for their points. Keep Copper if income would fall too low."""
        if card.name == "Estate" and state.supply.get("Province", 8) <= self.keep_estates:
            return "discard"
        if card.name == "Copper" and self.treasure_floor:
            # Both revealed cards are outside the player's zones.
            income = sum(c.stats.coins for c in player.all_cards() if c.is_treasure)
            if income < self.treasure_floor:
                return "keep"
        return None

    def choose_card_to_topdeck_from_hand(self, state, player, choices, reason=None):
        """Save draw for next turn, or put back points when another Action is available."""
        if reason != "artisan":
            return None
        draw = ["Laboratory", "Sentry", "Throne Room", "Smithy", "Candlestick Maker", "Artisan"]
        rest = ["Estate", "Duchy", "Province", "Copper", "Silver", "Gold"]
        return self._pick(choices, rest + draw[::-1] if player.actions else draw + rest)

    @staticmethod
    def _contested(state, counts):
        # Both piles start at ten on this board. Only use our own cards and
        # public pile sizes to see whether the other player has joined in.
        return any(
            state.supply.get(name, 10) + counts.get(name, 0) < 10
            for name in ("Laboratory", "Artisan")
        )

    def _limits(self, state, counts):
        if self.adapt_to_split and self._contested(state, counts):
            return min(1, self.artisans), min(1, self.thrones)
        return self.artisans, self.thrones

    def choose_free_gain(self, state, player, choices, context):
        """Finish Sentries, add Throne Rooms as draw grows, then take Duchies late."""
        if context.source != "Artisan":
            return super().choose_free_gain(state, player, choices, context)
        counts = Counter(context.owned_counts)
        labs, sentries = counts["Laboratory"], counts["Sentry"]
        thrones = counts["Throne Room"]
        _, throne_limit = self._limits(state, counts)
        order = []
        if state.supply.get("Province", 8) <= self.gain_provinces or labs >= self.gain_labs:
            order.append("Duchy")
        if sentries < self.sentries:
            order.append("Sentry")
        if thrones < throne_limit and labs + sentries >= self.throne_at + 2 * thrones:
            order.append("Throne Room")
        return self._pick(choices, [*order, "Laboratory", "Duchy", "Silver"])

    def choose_gain(self, state, player, choices):
        """Add Artisans after Laboratories. Stop at one of each support card if contested."""
        counts = Counter(c.name for c in player.all_cards())
        provinces = state.supply.get("Province", 8)
        labs, sentries = counts["Laboratory"], counts["Sentry"]
        thrones, artisans = counts["Throne Room"], counts["Artisan"]
        artisan_limit, throne_limit = self._limits(state, counts)
        income = counts["Copper"] + 2 * counts["Silver"] + 3 * counts["Gold"]
        order = []
        # A rival can take enough Laboratories to put our target out of reach.
        if (provinces <= self.score_provinces or labs >= self.score_labs
                or state.supply.get("Laboratory") == 0):
            order.append("Province")
        if provinces <= self.duchies:
            order.append("Duchy")
        if provinces <= self.estates:
            order.append("Estate")
        if artisan_limit and not artisans:
            order.append("Artisan")
        if sentries < self.sentries and player.turns_taken <= 10:
            order.append("Sentry")
        if 0 < artisans < artisan_limit and labs >= artisans:
            order.append("Artisan")
        if income < self.gold_below:
            order.append("Gold")
        order.extend(["Laboratory", "Gold"])
        if counts["Smithy"] < self.smithies:
            order.append("Smithy")
        targets = labs + sentries + int(bool(artisans or counts["Smithy"]))
        if thrones < throne_limit and targets >= 2 + 2 * thrones:
            order.append("Throne Room")
        if counts["Silver"] < 3 and (player.turns_taken < 5 or income < self.silver_below):
            order.append("Silver")
        if counts["Candlestick Maker"] < self.candles:
            order.append("Candlestick Maker")
        return self._pick(choices, order)


def create_sentry_artisan() -> EnhancedStrategy:
    return SentryArtisan(adapt_to_split=True)
