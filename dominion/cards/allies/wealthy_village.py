"""Implementation of the Wealthy Village card."""

from ..base_card import Card, CardCost, CardStats, CardType


class WealthyVillage(Card):
    def __init__(self):
        super().__init__(
            name="Wealthy Village",
            cost=CardCost(coins=5),
            stats=CardStats(cards=1, actions=2),
            types=[CardType.ACTION],
        )

    def on_gain(self, game_state, player):
        super().on_gain(game_state, player)
        treasures = {
            card.name for card in player.in_play if game_state.is_treasure(card)
        }
        if len(treasures) < 3:
            return

        game_state.gain_loot(player)
