"""Implementation of the Poor House card."""

from ..base_card import Card, CardCost, CardStats, CardType


class PoorHouse(Card):
    def __init__(self):
        super().__init__(
            name="Poor House",
            cost=CardCost(coins=1),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        game_state.reveal_cards(player, player.hand)
        treasure_count = sum(1 for card in player.hand if game_state.is_treasure(card))
        # The loss can exceed the $4 gained and eat into earlier coins.
        player.coins = max(0, player.coins + 4 - treasure_count)
