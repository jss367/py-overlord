from ..base_card import Card, CardCost, CardStats, CardType


class HuntingLodge(Card):
    def __init__(self):
        super().__init__(
            name="Hunting Lodge",
            cost=CardCost(coins=5),
            stats=CardStats(cards=1, actions=2),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        """You may discard your hand for +5 Cards."""
        # Lazy import to avoid circular import (ways package imports cards
        # registry at top level).
        from dominion.ways.chameleon import chameleon_plus_cards

        player = game_state.current_player

        if player.ai.should_discard_for_hunting_lodge(game_state, player):
            cards_to_discard = list(player.hand)
            player.hand = []
            game_state.discard_cards(player, cards_to_discard)
            # "+5 Cards" instruction — Way of the Chameleon swaps to +$5.
            chameleon_plus_cards(game_state, player, 5)
