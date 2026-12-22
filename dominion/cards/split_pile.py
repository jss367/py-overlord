from .base_card import Card


class SplitPileMixin(Card):
    """Mixin for cards that share a split pile."""

    partner_card_name: str = ""
    bottom: bool = False

    def starting_supply(self, game_state) -> int:
        # Empires split piles have five of each half regardless of player count.
        return 5

    def may_be_bought(self, game_state) -> bool:
        if game_state.top_supply_card(self.name) not in (None, self.name):
            return False
        return super().may_be_bought(game_state)


class TopSplitPileCard(SplitPileMixin):
    """Base class for the top card in a split pile."""

    bottom = False


class BottomSplitPileCard(SplitPileMixin):
    """Base class for the bottom card in a split pile."""

    bottom = True
