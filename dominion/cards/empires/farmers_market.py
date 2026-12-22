from ..base_card import Card, CardCost, CardStats, CardType


class FarmersMarket(Card):
    def __init__(self):
        super().__init__(
            name="Farmers' Market",
            cost=CardCost(coins=3),
            stats=CardStats(buys=1),
            types=[CardType.ACTION, CardType.GATHERING],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        if game_state.farmers_market_pile_tokens >= 4:
            player.vp_tokens += game_state.farmers_market_pile_tokens
            game_state.farmers_market_pile_tokens = 0
            if self in player.in_play:
                player.in_play.remove(self)
                game_state.trash_card(player, self)
        else:
            game_state.farmers_market_pile_tokens += 1
            player.coins += game_state.farmers_market_pile_tokens
