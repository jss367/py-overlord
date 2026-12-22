from ..base_card import Card, CardCost, CardStats, CardType

class Dismantle(Card):
    """Trashes a card for a Gold and a cheaper gain."""

    def __init__(self):
        super().__init__(
            name="Dismantle",
            cost=CardCost(coins=4),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        from ..gain_decisions import choose_free_gain, gain_menu, gain_selected

        player = game_state.current_player
        if not player.hand:
            return
        card = player.ai.choose_card_to_trash(game_state, list(player.hand))
        if card not in player.hand:
            card = player.hand[0]
        player.hand.remove(card)
        game_state.trash_card(player, card)
        cost = game_state.get_card_cost(player, card)
        if cost < 1:
            return
        limit = CardCost(cost, card.cost.potions, card.cost.debt)
        choices = [c for c in gain_menu(game_state, player, limit)
                   if (game_state.get_card_cost(player, c), c.cost.potions, c.cost.debt)
                   != limit.comparison_tuple()]
        choice = choose_free_gain(game_state, player, choices, self.name, card)
        gain_selected(game_state, player, choice, choices=choices, source=self.name, sacrificed=card)
        game_state.gain_from_supply(player, "Gold")
