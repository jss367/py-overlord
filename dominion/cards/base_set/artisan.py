"""Implementation of the Artisan card."""

from ..base_card import Card, CardCost, CardStats, CardType


class Artisan(Card):
    """Action ($6): Gain a card to your hand costing up to $5.

    Put a card from your hand onto your deck.
    """

    def __init__(self):
        super().__init__(
            name="Artisan",
            cost=CardCost(coins=6),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player

        # 1) Gain a card costing up to $5 to hand.
        from ..gain_decisions import gain_menu, gain_selected

        options = gain_menu(game_state, player, CardCost(5))
        if options:
            chosen = player.ai.choose_buy(game_state, options + [None])
            if chosen is None or chosen not in options:
                chosen = max(options, key=lambda c: (c.cost.coins, game_state.is_action(c), c.name))

            gain_selected(game_state, player, chosen, choices=options,
                          source=self.name, destination="hand")

        # 2) Put a card from hand onto your deck.
        if not player.hand:
            return

        topdeck_choice = player.ai.choose_card_to_topdeck_from_hand(
            game_state, player, list(player.hand), reason="artisan"
        )
        if topdeck_choice is None or topdeck_choice not in player.hand:
            topdeck_choice = min(
                player.hand, key=lambda c: (c.cost.coins, c.name)
            )

        player.hand.remove(topdeck_choice)
        player.deck.append(topdeck_choice)
        game_state.log_callback(
            (
                "action",
                player.ai.name,
                f"puts {topdeck_choice} onto deck via Artisan",
                {"topdecked": topdeck_choice.name},
            )
        )
