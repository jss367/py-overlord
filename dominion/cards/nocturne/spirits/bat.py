"""Bat — non-supply Night, $2."""

from ...base_card import Card, CardCost, CardStats, CardType


class Bat(Card):
    """You may trash up to 2 cards from hand. If you do, exchange this for a Vampire."""

    def __init__(self):
        super().__init__(
            name="Bat",
            cost=CardCost(coins=2),
            stats=CardStats(),
            types=[CardType.NIGHT],
        )

    def starting_supply(self, game_state) -> int:
        return 10

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        choices = list(player.hand)
        # Trash up to 2 junky cards
        to_trash = player.ai.choose_cards_to_trash(game_state, choices, min(2, len(choices)))
        trashed = False
        for card in (to_trash or [])[:2]:
            if card in player.hand:
                player.hand.remove(card)
                game_state.trash_card(player, card)
                trashed = True
        # Exchange Bat for a Vampire from the Vampire pile.
        if not trashed or self not in player.in_play or game_state.supply.get("Vampire", 0) <= 0:
            return
        player.in_play.remove(self)
        # Return the Bat to its pile.
        game_state.supply["Bat"] = game_state.supply.get("Bat", 0) + 1
        game_state.supply["Vampire"] -= 1
        from ...registry import get_card

        player.discard.append(get_card("Vampire"))
        game_state.notify_supply_removal("Vampire")
