from ..base_card import Card, CardCost, CardStats, CardType


class NobleBrigand(Card):
    def __init__(self):
        super().__init__(
            name="Noble Brigand",
            cost=CardCost(coins=4),
            stats=CardStats(coins=1),
            types=[CardType.ACTION, CardType.ATTACK],
        )

    def play_effect(self, game_state):
        self._attack(game_state, on_buy=False)

    def on_buy(self, game_state):
        self._attack(game_state, on_buy=True)

    def _attack(self, game_state, *, on_buy):
        attacker = game_state.current_player
        trashed = []

        def raid(target):
            revealed = []
            for _ in range(2):
                if not target.deck and target.discard:
                    target.shuffle_discard_into_deck()
                if not target.deck:
                    break
                revealed.append(game_state.reveal_card(target, target.deck.pop()))

            saw_treasure = any(game_state.is_treasure(card) for card in revealed)
            eligible = [c for c in revealed if c.name in {"Silver", "Gold"}]
            if eligible:
                chosen = max(eligible, key=lambda c: c.cost.coins)
                revealed.remove(chosen)
                game_state.trash_card(target, chosen)
                trashed.append(chosen)
            game_state.discard_cards(target, revealed)
            if not saw_treasure:
                game_state.gain_from_supply(target, "Copper")

        for target in game_state.opponents_in_order(attacker):
            # Reactions to playing an Attack do not fire on a purchase.
            if on_buy:
                raid(target)
            else:
                game_state.attack_player(target, raid, attacker=attacker, attack_card=self)
        for card in trashed:
            if card in game_state.trash:
                game_state.trash.remove(card)
                game_state.gain_card(attacker, card, from_supply=False)
