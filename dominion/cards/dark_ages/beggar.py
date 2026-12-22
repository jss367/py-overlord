from ..base_card import Card, CardCost, CardStats, CardType


class Beggar(Card):
    def __init__(self):
        super().__init__(
            name="Beggar",
            cost=CardCost(coins=2),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.REACTION],
        )

    def react_before_attack(self, state, player, attacker, attack_card):
        if not player.ai.should_discard_beggar(state, player, attacker, attack_card):
            return
        player.hand.remove(self)
        state.discard_card(player, self)
        state.gain_from_supply(player, "Silver", destination="deck")
        state.gain_from_supply(player, "Silver")

    def play_effect(self, game_state):
        for _ in range(3):
            game_state.gain_from_supply(
                game_state.current_player, "Copper", destination="hand"
            )
