from ..base_card import Card, CardCost, CardStats, CardType


class TreasureMap(Card):
    """Action ($4): Trash this and another Treasure Map from your hand.
    If you trashed two Treasure Maps, gain 4 Golds, putting them on top of your deck.
    """

    def __init__(self):
        super().__init__(
            name="Treasure Map",
            cost=CardCost(coins=4),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player

        # A replay or a Map set aside by Prince cannot trash itself.
        trashed_self = self in player.in_play
        if trashed_self:
            player.in_play.remove(self)
            game_state.trash_card(player, self)

        # Find another Treasure Map in hand.
        other = next((c for c in player.hand if c.name == "Treasure Map"), None)
        if other is None:
            return

        player.hand.remove(other)
        game_state.trash_card(player, other)
        if not trashed_self:
            return

        # Gain 4 Golds onto the top of the deck.
        for _ in range(4):
            if game_state.supply.get("Gold", 0) <= 0:
                break
            game_state.supply["Gold"] -= 1
            game_state.gain_card(player, get_card("Gold"), to_deck=True)
