from ..base_card import Card, CardCost, CardStats, CardType


class Farmhands(Card):
    """On gain, optionally set aside an Action or Treasure for next turn."""

    def __init__(self):
        super().__init__(
            name="Farmhands",
            cost=CardCost(coins=4),
            stats=CardStats(cards=1, actions=2),
            types=[CardType.ACTION],
        )

    def on_gain(self, game_state, player):
        super().on_gain(game_state, player)
        eligible = [
            c for c in player.hand
            if game_state.is_action(c) or game_state.is_treasure(c)
        ]
        if not eligible:
            return
        chooser = getattr(player.ai, "choose_card_to_set_aside_for_farmhands", None)
        if chooser is None:
            choice = eligible[0]
        else:
            choice = chooser(game_state, player, list(eligible))
            if choice is None:
                return
        if choice not in eligible:
            return
        player.hand.remove(choice)
        player.farmhands_set_aside.append(choice)
