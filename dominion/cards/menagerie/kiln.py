"""Kiln - Action from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


class Kiln(Card):
    """Gain two coins and copy the next card played this turn."""

    def __init__(self):
        super().__init__(
            name="Kiln",
            cost=CardCost(coins=5),
            stats=CardStats(coins=2),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        # Mark the next card play to be copied
        player.kiln_pending = getattr(player, "kiln_pending", 0) + 1
