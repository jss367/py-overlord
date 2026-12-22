from ..base_card import CardCost, CardStats, CardType
from ..split_pile import TopSplitPileCard


class Patrician(TopSplitPileCard):
    partner_card_name = "Emporium"
    def __init__(self):
        super().__init__(
            name="Patrician",
            cost=CardCost(coins=2),
            stats=CardStats(cards=1, actions=1),
            types=[CardType.ACTION],
        )


    def play_effect(self, game_state):
        player = game_state.current_player
        if not player.deck and player.discard:
            player.shuffle_discard_into_deck()
        if player.deck:
            top = player.deck[-1]
            game_state.log_callback(("action", player.ai.name, f"reveals {top.name}", {}))
            game_state.reveal_card(player, top)
            # This is a reveal and put-into-hand, not a second +Card.
            if (
                player.deck
                and player.deck[-1] is top
                and game_state.get_card_cost(game_state.turn_player, top) >= 5
            ):
                player.hand.append(player.deck.pop())
