"""Patron: Action ($4). +1 Villager. +$2.

Receive a Coffer for each explicit reveal in an Action phase.
"""

from ..base_card import Card, CardCost, CardStats, CardType


class Patron(Card):
    def __init__(self) -> None:
        super().__init__(
            name="Patron",
            cost=CardCost(coins=4),
            stats=CardStats(coins=2),
            types=[CardType.ACTION, CardType.REACTION],
        )

    def play_effect(self, game_state):
        game_state.current_player.villagers += 1

    def on_reveal(self, game_state, player) -> None:
        """Hook used by code paths that explicitly reveal cards."""
        if game_state.phase in ("start", "action"):
            player.coin_tokens += 1
