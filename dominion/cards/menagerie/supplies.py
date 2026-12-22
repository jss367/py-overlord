"""Supplies - Treasure from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


HORSE_PILE_COUNT = 30


class Supplies(Card):
    """Gain a Horse onto your deck when played."""

    def __init__(self):
        super().__init__(
            name="Supplies",
            cost=CardCost(coins=2),
            stats=CardStats(coins=1),
            types=[CardType.TREASURE],
        )

    def get_additional_non_supply_piles(self) -> dict[str, int]:
        return {"Horse": HORSE_PILE_COUNT}

    def play_effect(self, game_state):
        from ..registry import get_card

        if game_state.supply.get("Horse", 0) > 0:
            game_state.supply["Horse"] -= 1
            game_state.gain_card(game_state.current_player, get_card("Horse"), to_deck=True)
