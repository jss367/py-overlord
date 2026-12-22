"""Pixie — $2 Action.

+1 Card and +1 Action. You may trash Pixie to receive the Boon twice.
(Heirloom: Goat.)
"""

from ..base_card import Card, CardCost, CardStats, CardType


class Pixie(Card):
    heirloom = "Goat"
    uses_boons = True
    nocturne_piles = {"Wish": 12}

    def __init__(self):
        super().__init__(
            name="Pixie",
            cost=CardCost(coins=2),
            stats=CardStats(cards=1, actions=1),
            types=[CardType.ACTION, CardType.FATE],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        boon = game_state.draw_boon()
        if not boon:
            return
        if self in player.in_play and player.ai.should_play_pixie_for_boon(game_state, player, boon):
            player.in_play.remove(self)
            game_state.trash_card(player, self)
            game_state.resolve_boon(player, boon, times=2)
        else:
            game_state.discard_boon(boon)
