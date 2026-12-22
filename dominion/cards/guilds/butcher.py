from ..base_card import Card, CardCost, CardStats, CardType


class Butcher(Card):
    """Trash-for-benefit card that uses Coin tokens to upgrade gains."""

    def __init__(self):
        super().__init__(
            name="Butcher",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        from ..gain_decisions import choose_free_gain, gain_menu, gain_selected

        player = game_state.current_player
        player.coin_tokens += 2
        if not player.hand:
            return

        # Keep paid upgrades separate from ordinary trashing decisions.
        choose = getattr(player.ai, "choose_butcher_trash", player.ai.choose_card_to_trash)
        trashed = choose(game_state, [*player.hand, None])
        if trashed is None or trashed not in player.hand:
            return
        player.hand.remove(trashed)
        game_state.trash_card(player, trashed)

        # Choose a single replacement after any on-trash effects. The AI
        # spends only the Coffers required to reach its chosen card.
        base = game_state.get_card_cost(player, trashed)
        limit = CardCost(base + player.coin_tokens, trashed.cost.potions, trashed.cost.debt)
        choices = gain_menu(game_state, player, limit)
        target = choose_free_gain(game_state, player, choices, self.name, trashed)
        if target is None:
            return
        spent = max(0, game_state.get_card_cost(player, target) - base)
        player.coin_tokens -= spent
        gain_selected(
            game_state, player, target, choices=choices, source=self.name, sacrificed=trashed, spent=spent
        )
