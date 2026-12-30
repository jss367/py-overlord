from ..base_card import Card, CardCost, CardStats, CardType


class Graverobber(Card):
    def __init__(self):
        super().__init__(
            name="Graverobber",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        options = []
        trash_candidates = [
            c for c in game_state.trash if 3 <= game_state.get_card_cost(player, c) <= 6
        ]
        if trash_candidates:
            options.append("gain_from_trash")
        action_in_hand = [c for c in player.hand if game_state.is_action(c)]
        if action_in_hand:
            options.append("upgrade")
        if not options:
            return
        mode = player.ai.choose_graverobber_mode(game_state, player, options)
        if mode not in options:
            mode = options[0]
        from ..allies._rules import select_modes

        def resolve(mode):
            if mode == "gain_from_trash":
                self._gain_from_trash(game_state, player, trash_candidates)
            else:
                self._upgrade(game_state, player, action_in_hand)

        for mode in select_modes(
            game_state, player, self, ["gain_from_trash", "upgrade"], [mode]
        ):
            resolve(mode)

    def _gain_from_trash(self, game_state, player, candidates):
        if not candidates:
            return
        choice = player.ai.choose_card_to_gain_with_graverobber(
            game_state, player, candidates, "gain_from_trash"
        )
        if not choice or choice not in candidates:
            choice = candidates[0]
        game_state.trash.remove(choice)
        game_state.gain_card(player, choice, to_deck=True, from_supply=False)

    def _upgrade(self, game_state, player, action_cards):
        if not action_cards:
            return
        choice = player.ai.choose_card_to_trash_for_graverobber(
            game_state, player, action_cards
        )
        if not choice or choice not in action_cards:
            choice = action_cards[0]
        trashed_cost = game_state.get_card_cost(player, choice)
        player.hand.remove(choice)
        game_state.trash_card(player, choice)
        max_cost = trashed_cost + 3
        gain_options = []
        # Spoils and other non-Supply piles are never legal gains.
        for _, card, _ in game_state._iter_gainable_supply_cards():
            if card.cost.potions or card.cost.debt:
                continue
            if game_state.get_card_cost(player, card) <= max_cost:
                gain_options.append(card)
        if not gain_options:
            return
        gain_choice = player.ai.choose_card_to_gain_with_graverobber(
            game_state, player, gain_options, "upgrade"
        )
        if not gain_choice or gain_choice not in gain_options:
            gain_choice = max(gain_options, key=lambda c: (c.cost.coins, c.name))
        game_state.gain_from_supply(player, gain_choice.name)
