"""Implementation of the Wealthy Village card."""

import random

from ..base_card import Card, CardCost, CardStats, CardType
from ..plunder import LOOT_CARD_NAMES


class WealthyVillage(Card):
    def __init__(self):
        super().__init__(
            name="Wealthy Village",
            cost=CardCost(coins=5),
            stats=CardStats(cards=1, actions=2),
            types=[CardType.ACTION],
        )

    def on_gain(self, game_state, player):
        from ..registry import get_card

        super().on_gain(game_state, player)
        treasures = {card.name for card in player.in_play if game_state.is_treasure(card)}
        if len(treasures) < 3:
            return

        # Normal setup handles Loot through the shared Loot helper. Some
        # custom setups supply an explicit, possibly exhausted inventory.
        if not any(name in game_state.supply for name in LOOT_CARD_NAMES):
            game_state._gain_random_loot(player)
            return
        available = [
            name for name in LOOT_CARD_NAMES if game_state.supply.get(name, 0) > 0
        ]
        if not available:
            return

        loot_name = random.choice(available)
        game_state.supply[loot_name] -= 1
        loot = get_card(loot_name)
        game_state.gain_card(player, loot)
