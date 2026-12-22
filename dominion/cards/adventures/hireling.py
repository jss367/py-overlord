"""Hireling (Adventures) — $6 Action-Duration."""

from ..base_card import Card, CardCost, CardStats, CardType


class Hireling(Card):
    def __init__(self):
        super().__init__(
            name="Hireling",
            cost=CardCost(coins=6),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.DURATION],
        )
        self.duration_persistent = True

    def play_effect(self, game_state):
        game_state.current_player.duration.append(self)

    def on_duration(self, game_state):
        game_state.draw_cards(game_state.current_player, 1)
