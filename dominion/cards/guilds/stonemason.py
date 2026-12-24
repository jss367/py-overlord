from ..base_card import Card, CardCost, CardStats, CardType


class Stonemason(Card):
    """Trash a card for two cheaper cards, or overpay on purchase for two Actions."""

    def __init__(self):
        super().__init__(
            name="Stonemason",
            cost=CardCost(coins=2),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        if not player.hand:
            return
        trash = player.ai.choose_card_to_trash(game_state, list(player.hand))
        if trash not in player.hand:
            trash = player.hand[0]
        player.hand.remove(trash)
        game_state.trash_card(player, trash)
        limit = CardCost(
            game_state.get_card_cost(player, trash), trash.cost.potions, trash.cost.debt
        )
        self._gain_twice(game_state, player, limit, trash)

    def may_overpay(self, game_state) -> bool:
        return True

    def on_overpay(self, game_state, player, amount: int, gained_card=None) -> None:
        if amount > 0:
            self._gain_twice(game_state, player, CardCost(amount))

    def _gain_twice(self, state, player, limit, trash=None):
        from dominion.ai.gain_context import FreeGainContext
        from ..gain_decisions import choose_free_gain, gain_menu, gain_selected

        previous = None
        for number in (1, 2):
            # Rebuild after the first gain. Both gains may come from one pile.
            choices = gain_menu(state, player, limit)
            if trash is None:
                choices = [
                    c
                    for c in choices
                    if state.is_action(c) and state.get_card_cost(player, c) == limit.coins
                ]
            else:
                choices = [
                    c
                    for c in choices
                    if (state.get_card_cost(player, c), c.cost.potions, c.cost.debt)
                    != limit.comparison_tuple()
                ]
            if not choices:
                return
            context = FreeGainContext.build(
                state,
                player,
                self.name,
                sacrificed=trash,
                gain_number=number,
                previous_gain=previous,
            )
            choice = choose_free_gain(state, player, choices, self.name, trash, context=context)
            previous = gain_selected(
                state,
                player,
                choice,
                choices=choices,
                source=self.name,
                sacrificed=trash,
                context=context,
            )
