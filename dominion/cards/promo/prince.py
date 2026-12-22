from ..base_card import Card, CardCost, CardStats, CardType


class Prince(Card):
    """Play the same set-aside Actions at the start of each turn."""

    def __init__(self):
        super().__init__(
            name="Prince",
            cost=CardCost(coins=8),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.DURATION, CardType.COMMAND],
        )
        self.duration_persistent = True
        self._targets = []

    def set_aside_for_owner(self, player):
        return [card for owner, card in self._targets if owner is player]

    def play_effect(self, game_state):
        from ..allies._rules import at_most, effective_cost

        player = game_state.current_player
        eligible = [
            card
            for card in player.hand
            if game_state.is_action(card)
            and not card.is_duration
            and not game_state.is_command(card)
            and at_most(effective_cost(game_state, card), CardCost(coins=4))
        ]
        if not eligible:
            return
        choice = player.ai.choose_prince_target(game_state, player, eligible + [None])
        if choice not in eligible:
            return
        player.hand.remove(choice)
        choice.permanent_set_aside = True
        self._targets.append((player, choice))
        # One recurring callback plays all targets of this physical Prince.
        if self not in player.duration:
            player.duration.append(self)

    def on_duration(self, game_state):
        player = game_state.current_player
        for card in self.set_aside_for_owner(player):
            game_state.play_action_indirectly(player, card)
