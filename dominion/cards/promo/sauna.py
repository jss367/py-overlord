from ..base_card import CardCost, CardStats, CardType
from ..split_pile import TopSplitPileCard


class Sauna(TopSplitPileCard):
    partner_card_name = "Avanto"

    def __init__(self):
        super().__init__(
            name="Sauna",
            cost=CardCost(coins=4),
            stats=CardStats(cards=1, actions=1),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        player.saunas_played += 1
        avantos = [card for card in player.hand if card.name == "Avanto"]
        if not avantos:
            return
        if not player.ai.should_play_avanto_from_sauna(game_state, player):
            return
        target = avantos[0]
        if not game_state.move_card_from_hand_to_play(player, target):
            return
        game_state.play_action_indirectly(
            player, target, blocked_return_zone=player.hand
        )
