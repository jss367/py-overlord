from ..base_card import Card, CardCost, CardStats, CardType


class Inn(Card):
    def __init__(self):
        super().__init__(
            name="Inn",
            cost=CardCost(coins=5),
            stats=CardStats(actions=2, cards=2),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        from ._discard import discard_from_hand

        discard_from_hand(game_state, game_state.current_player, 2, "inn")

    def on_gain(self, game_state, player):
        """Shuffle any Actions from the discard pile back into the deck."""

        super().on_gain(game_state, player)

        actions = [c for c in player.discard if game_state.is_action(c)]
        choose = getattr(player.ai, "choose_inn_actions", None)
        picks = choose(game_state, player, actions.copy()) if choose else actions
        chosen = [c for c in actions if c in (picks or ())]
        if not chosen:
            return
        game_state.log_callback((
            "action", player.ai.name, "reveals Actions for Inn",
            {"revealed_cards": [c.name for c in chosen]},
        ))
        game_state.reveal_cards(player, chosen)
        # Shuffle only the selected Actions and the existing deck. Keep the
        # remaining discard accessible after the usual shuffle triggers. Reuse
        # the original discard list so recorded gain destinations (e.g. the
        # gained Inn itself) stay valid for later gain reactions.
        original = player.discard
        remaining = [c for c in original if c not in chosen]
        player.discard = player.deck + chosen
        player.deck = []
        player.shuffle_discard_into_deck()
        original[:] = remaining + player.discard
        player.discard = original
