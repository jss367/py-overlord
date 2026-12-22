from ..base_card import CardCost, CardStats, CardType
from ..split_pile import BottomSplitPileCard


class Plunder(BottomSplitPileCard):
    partner_card_name = "Encampment"

    def __init__(self):
        super().__init__(
            name="Plunder",
            cost=CardCost(coins=5),
            stats=CardStats(coins=2),
            types=[CardType.TREASURE],
        )

    def play_effect(self, game_state):
        game_state.current_player.vp_tokens += 1
