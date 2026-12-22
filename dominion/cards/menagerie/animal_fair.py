"""Animal Fair - Action from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


class AnimalFair(Card):
    """Gives four coins and one Buy per empty Supply pile."""

    def __init__(self):
        super().__init__(
            name="Animal Fair",
            cost=CardCost(coins=7),
            stats=CardStats(coins=4),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        game_state.current_player.buys += game_state.empty_piles
