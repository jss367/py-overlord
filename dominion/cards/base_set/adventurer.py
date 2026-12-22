"""Implementation of the Adventurer treasure hunter."""

from ..base_card import Card, CardCost, CardStats, CardType


class Adventurer(Card):
    def __init__(self):
        super().__init__(
            name="Adventurer",
            cost=CardCost(coins=6),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player

        revealed = []
        treasures_found = 0
        while treasures_found < 2:
            if not player.deck and player.discard:
                player.shuffle_discard_into_deck()

            if not player.deck:
                break

            card = game_state.reveal_card(player, player.deck.pop())
            if game_state.is_treasure(card):
                player.hand.append(card)
                treasures_found += 1
            else:
                revealed.append(card)
        # Keep revealed cards out of the reshuffle until the search ends.
        game_state.discard_cards(player, revealed)
