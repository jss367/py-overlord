from ..base_card import Card, CardCost, CardStats, CardType


class Mint(Card):
    def __init__(self):
        super().__init__(
            name="Mint",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        treasures = [c for c in player.hand if game_state.is_treasure(c)]
        if not treasures:
            return
        chosen = player.ai.choose_treasure(game_state, treasures + [None])
        if chosen in treasures:
            game_state.gain_from_supply(player, chosen.name)

    def on_gain(self, game_state, player):
        super().on_gain(game_state, player)
        # Use the game's Treasure check so Curses played as Treasures via
        # Charlatan are also trashed when Mint is gained (Prosperity 2E
        # rulebook explicitly calls this out).
        treasures = [
            c for c in player.in_play if game_state.is_treasure(c) and not c.is_duration
        ]
        for treasure in treasures:
            player.in_play.remove(treasure)
        game_state.trash_cards_together(player, treasures)
