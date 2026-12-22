from dominion.cards.base_card import CardCost
from .base_event import Event


class Looting(Event):
    """Event that gains a random Loot when bought."""

    def __init__(self):
        super().__init__("Looting", CardCost(coins=6))

    def on_buy(self, game_state, player) -> None:
        game_state.gain_loot(player)
