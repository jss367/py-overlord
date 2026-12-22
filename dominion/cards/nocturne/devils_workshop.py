"""Devil's Workshop — $4 Night.

Gain Gold, a card costing up to $4, or an Imp after zero, one, or more gains.
"""

from ..base_card import Card, CardCost, CardStats, CardType


class DevilsWorkshop(Card):
    nocturne_piles = {"Imp": 13}

    def __init__(self):
        super().__init__(
            name="Devil's Workshop",
            cost=CardCost(coins=4),
            stats=CardStats(),
            types=[CardType.NIGHT],
        )

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player
        gained = getattr(player, "cards_gained_this_turn_count", 0)

        if gained >= 2:
            if game_state.supply.get("Imp", 0) > 0:
                game_state.supply["Imp"] -= 1
                game_state.gain_card(player, get_card("Imp"))
            return
        if gained == 0:
            game_state.gain_from_supply(player, "Gold")
            return

        from ..gain_decisions import gain_menu, gain_selected

        options = gain_menu(game_state, player, CardCost(coins=4))
        if options:
            choice = player.ai.choose_card_to_gain_up_to(game_state, player, options, 4)
            if choice not in options:
                choice = max(options, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
            gain_selected(game_state, player, choice, choices=options, source=self.name)
