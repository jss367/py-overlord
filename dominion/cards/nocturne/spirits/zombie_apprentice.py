"""Zombie Apprentice — non-supply Action, $3."""

from ...base_card import Card, CardCost, CardStats, CardType


class ZombieApprentice(Card):
    """You may trash an Action for three cards and one Action."""

    def __init__(self):
        super().__init__(
            name="Zombie Apprentice",
            cost=CardCost(coins=3),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.ZOMBIE],
        )

    def starting_supply(self, game_state) -> int:
        return 1

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        actions = [c for c in player.hand if game_state.is_action(c)]
        if not actions:
            return
        choice = player.ai.choose_card_to_trash(game_state, actions)
        if choice in actions:
            player.hand.remove(choice)
            game_state.trash_card(player, choice)
            game_state.draw_cards(player, 3)
            if not player.ignore_action_bonuses:
                player.actions += 1
