from ..base_card import Card, CardCost, CardStats, CardType


class Doctor(Card):
    """Reveals and trashes junk from the top of the deck."""

    def __init__(self):
        super().__init__(
            name="Doctor",
            cost=CardCost(coins=3),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        name = self._choose_junk_name(player)

        revealed: list = []
        for _ in range(3):
            if not player.deck and player.discard:
                player.shuffle_discard_into_deck()
            if not player.deck:
                break
            revealed.append(game_state.reveal_card(player, player.deck.pop()))

        if not revealed:
            return

        kept = []
        for card in revealed:
            if card.name == name:
                game_state.trash_card(player, card)
            else:
                kept.append(card)
        if kept:
            ordered = player.ai.order_cards_for_topdeck(game_state, player, list(kept))
            if not ordered or len(ordered) != len(kept) or set(ordered) != set(kept):
                ordered = kept
            player.deck.extend(reversed(ordered))

    def _choose_junk_name(self, player) -> str:
        if player.count_in_deck("Curse"):
            return "Curse"
        if player.count_in_deck("Estate"):
            return "Estate"
        if player.count_in_deck("Copper"):
            return "Copper"
        return "Estate"

    # --- Guilds Overpay ------------------------------------------------

    def may_overpay(self, game_state) -> bool:
        return True

    def on_overpay(
        self, game_state, player, amount: int, gained_card=None
    ) -> None:
        """For each $1 overpaid, peek the top card and trash/discard/topdeck it."""
        if amount <= 0:
            return

        for _ in range(amount):
            if not player.deck and player.discard:
                player.shuffle_discard_into_deck()
            if not player.deck:
                return

            top = player.deck.pop()
            decision = player.ai.choose_doctor_overpay_action(game_state, player, top)

            if decision == "trash":
                game_state.trash_card(player, top)
            elif decision == "discard":
                game_state.discard_card(player, top)
            else:  # "topdeck" or any unknown answer → put it back
                player.deck.append(top)
