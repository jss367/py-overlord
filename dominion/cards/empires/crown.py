from ..base_card import Card, CardCost, CardStats, CardType


class Crown(Card):
    """Lets you double-play an Action (action phase) or Treasure (treasure phase)."""

    def __init__(self):
        super().__init__(
            name="Crown",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.TREASURE],
        )

    def play_effect(self, game_state):
        """Play another card from hand twice based on the current phase."""

        player = game_state.current_player

        if game_state.phase in ("start", "action"):
            targets = [card for card in player.hand if game_state.is_action(card)]
            if not targets:
                return

            choice = player.ai.choose_action(game_state, targets + [None])
            if choice is None:
                choice = targets[0]

            if not game_state.move_card_from_hand_to_play(player, choice):
                return

            for _ in range(2):
                if not game_state.play_action_indirectly(
                    player, choice, blocked_return_zone=player.hand
                ):
                    break
        elif game_state.phase in ("treasure", "buy"):
            treasures = [card for card in player.hand if game_state.is_treasure(card)]
            if not treasures:
                return

            choice = player.ai.choose_treasure(game_state, treasures + [None])
            if choice is None:
                choice = treasures[0]

            if not game_state.move_card_from_hand_to_play(player, choice):
                return

            for _ in range(2):
                game_state.play_treasure_indirectly(player, choice)
        else:
            return

        from ..allies._rules import retain_multiplier

        retain_multiplier(player, self, choice)
