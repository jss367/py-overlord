from ..base_card import Card, CardCost, CardStats, CardType


class Temple(Card):
    def __init__(self):
        super().__init__(
            name="Temple",
            cost=CardCost(coins=4),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.GATHERING],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        player.vp_tokens += 1
        selected = []
        available = list(player.hand)
        while available and len(selected) < 3:
            choice = player.ai.choose_card_to_trash(game_state, list(available))
            if choice not in available:
                if selected:
                    break
                choice = available[0]
            selected.append(choice)
            available = [c for c in available if c.name != choice.name]
        for card in selected:
            player.hand.remove(card)
        game_state.trash_cards_together(player, selected)
        game_state.temple_pile_tokens += 1

    def on_gain(self, game_state, player):
        super().on_gain(game_state, player)
        if game_state.temple_pile_tokens:
            player.vp_tokens += game_state.temple_pile_tokens
            game_state.temple_pile_tokens = 0
