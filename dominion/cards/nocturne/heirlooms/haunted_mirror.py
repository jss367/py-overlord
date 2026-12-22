"""Haunted Mirror — Cemetery's Heirloom."""

from ...base_card import Card, CardCost, CardStats, CardType


class HauntedMirror(Card):
    """When trashed, you may discard an Action to gain a Ghost."""

    def __init__(self):
        super().__init__(
            name="Haunted Mirror",
            cost=CardCost(coins=0),
            stats=CardStats(coins=1),
            types=[CardType.TREASURE, CardType.HEIRLOOM],
        )

    def starting_supply(self, game_state) -> int:  # pragma: no cover
        return 0

    def on_trash(self, game_state, player):
        actions_in_hand = [c for c in player.hand if game_state.is_action(c)]
        if not actions_in_hand:
            return
        chosen = player.ai.should_play_haunted_mirror_action_discard(
            game_state, player, actions_in_hand
        )
        if chosen is None or chosen not in actions_in_hand:
            return
        player.hand.remove(chosen)
        game_state.discard_card(player, chosen)
        if game_state.supply.get("Ghost", 0) <= 0:
            return
        game_state.supply["Ghost"] -= 1
        from ...registry import get_card

        game_state.gain_card(player, get_card("Ghost"))
