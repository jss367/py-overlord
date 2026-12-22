"""Implementation of the Paddock horse gainer."""

from ..base_card import Card, CardCost, CardStats, CardType


class Paddock(Card):
    def __init__(self):
        super().__init__(
            name="Paddock",
            cost=CardCost(coins=5),
            stats=CardStats(coins=2),
            types=[CardType.ACTION],
        )

    def get_additional_non_supply_piles(self) -> dict[str, int]:
        from .supplies import HORSE_PILE_COUNT

        return {"Horse": HORSE_PILE_COUNT}

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player
        for _ in range(2):
            if game_state.supply.get("Horse", 0) <= 0:
                break
            game_state.supply["Horse"] -= 1
            game_state.gain_card(player, get_card("Horse"))
        if not player.ignore_action_bonuses:
            player.actions += game_state.empty_piles
