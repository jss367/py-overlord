from ..base_card import CardCost, CardStats, CardType
from ..split_pile import BottomSplitPileCard


class BustlingVillage(BottomSplitPileCard):
    partner_card_name = "Settlers"

    def __init__(self):
        super().__init__(
            name="Bustling Village",
            cost=CardCost(coins=5),
            stats=CardStats(actions=3, cards=1),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        settlers = next((c for c in player.discard if c.name == "Settlers"), None)
        if settlers is not None:
            player.discard.remove(settlers)
            player.hand.append(settlers)
