from ..base_card import Card, CardCost, CardStats, CardType


class HornOfPlenty(Card):
    """Gain a card costing up to one coin per distinct name in play."""

    def __init__(self):
        super().__init__(
            name="Horn of Plenty",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.TREASURE],
        )

    def play_effect(self, game_state):
        from ..gain_decisions import choose_free_gain, gain_menu, gain_selected

        player = game_state.current_player
        limit = CardCost(coins=len({card.name for card in player.in_play}))
        choices = gain_menu(game_state, player, limit)
        choice = choose_free_gain(game_state, player, choices, self.name)
        gained = gain_selected(game_state, player, choice, choices=choices, source=self.name)
        if gained and gained.is_victory and self in player.in_play:
            player.in_play.remove(self)
            game_state.trash_card(player, self)
