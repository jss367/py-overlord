"""Goatherd - Action from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


class Goatherd(Card):
    """Draw for each card the player to your right trashed last turn."""

    def __init__(self):
        super().__init__(
            name="Goatherd",
            cost=CardCost(coins=3),
            stats=CardStats(actions=1),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player

        # Optional trash
        if player.hand:
            choice = player.ai.choose_card_to_trash(game_state, list(player.hand))
            if choice is not None and choice in player.hand:
                player.hand.remove(choice)
                game_state.trash_card(player, choice)

        right = game_state.players[game_state.players.index(player) - 1]
        if right.cards_trashed_last_turn:
            game_state.draw_cards(player, right.cards_trashed_last_turn)
