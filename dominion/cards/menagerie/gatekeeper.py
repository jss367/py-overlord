"""Implementation of the Gatekeeper card from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


class Gatekeeper(Card):
    """Gatekeeper - Action/Duration/Attack ($5)

    At the start of your next turn, +$3.
    Until then, when another player gains an Action or Treasure card
    they don't have a copy of in Exile, they Exile it.
    """

    def __init__(self):
        super().__init__(
            name="Gatekeeper",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.DURATION, CardType.ATTACK],
        )
        self._marks = []

    def play_effect(self, game_state):
        player = game_state.current_player
        player.duration.append(self)

        # Each play may hit a different set of opponents, even on a replay.
        affected = []
        self._marks.append(affected)

        def mark(target):
            target.gatekeeper_attacks += 1
            affected.append(target)

        for target in game_state.opponents_in_order(player):
            game_state.attack_player(target, mark, attacker=player, attack_card=self)

    def on_duration(self, game_state):
        game_state.current_player.coins += 3
        if self._marks:
            for target in self._marks.pop(0):
                target.gatekeeper_attacks -= 1
