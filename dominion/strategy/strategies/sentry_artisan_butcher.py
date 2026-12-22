"""Use Butcher to finish a contested Laboratory race."""

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from dominion.strategy.strategies.sentry_artisan import SentryArtisan


class SentryArtisanButcher(SentryArtisan):
    """Gain a single Butcher with Artisan once the shared Laboratories run out."""

    def __init__(self, **kwargs):
        kwargs.setdefault("adapt_to_split", True)
        super().__init__(**kwargs)
        self.name = "Sentry Artisan Butcher"
        self.description = (
            "Play Sentry Artisan until the contested Laboratory pile runs out. "
            "Gain one Butcher with Artisan and upgrade spare cards into Provinces "
            "while protecting the next Province purchase."
        )
        artisan = next(
            i
            for i, rule in enumerate(self.action_priority)
            if rule.card_name == "Artisan"
        )
        self.action_priority.insert(artisan, PriorityRule("Butcher"))

    def choose_action(self, state, player, choices):
        """Use the last Action for Butcher over Artisan. With two Actions, play Artisan first."""
        pick = super().choose_action(state, player, choices)
        if getattr(state, "_choosing_main_action_phase", False):
            if pick and pick.name == "Butcher" and player.actions > 1:
                return self._pick(choices, ["Artisan"]) or pick
        elif not pick or pick.name == "Artisan":
            # Throne Room still doubles draw first.
            return self._pick(choices, ["Butcher"]) or pick
        return pick

    def _want_butcher(self, state, counts):
        return (
            state.supply.get("Laboratory") == 0
            and state.supply.get("Province", 0) > 1
            and not counts.get("Butcher")
            and self._contested(state, counts)
        )

    def choose_free_gain(self, state, player, choices, context):
        """When contested Laboratories run out, gain one Butcher with Artisan if at least two Provinces remain."""
        if context.source == "Butcher":
            return self._pick(choices, ["Province"])
        if context.source == "Artisan" and self._want_butcher(
            state, context.owned_counts
        ):
            butcher = self._pick(choices, ["Butcher"])
            if butcher:
                return butcher
        return super().choose_free_gain(state, player, choices, context)

    def choose_trash(self, state, player, choices):
        """Upgrade to Province. Preserve an affordable $8 purchase unless taking the last Province."""
        # Butcher has already added two Coffers. Sentry uses a separate hook.
        left = state.supply.get("Province", 0)
        if not left:
            return None
        hand = {c.name: c for c in choices if c}
        money = (
            player.coins
            + player.coin_tokens
            + sum(c.stats.coins for c in choices if c and c.is_treasure)
        )
        for name in (
            "Artisan",
            "Sentry",
            "Laboratory",
            "Gold",
            "Throne Room",
            "Silver",
            "Duchy",
        ):
            card = hand.get(name)
            if not card:
                continue
            fee = 8 - card.cost.coins
            if fee > player.coin_tokens:
                continue
            remaining = money - fee - (card.stats.coins if card.is_treasure else 0)
            if left > 1 and money >= 8 and remaining < 8:
                continue
            return card
        return None


def create_sentry_artisan_butcher() -> EnhancedStrategy:
    return SentryArtisanButcher()
