"""Coven - Action-Attack from Menagerie."""

from ..base_card import Card, CardCost, CardStats, CardType


class Coven(Card):
    """Each opponent exiles a Curse, or discards all exiled Curses if unable."""

    def __init__(self):
        super().__init__(
            name="Coven",
            cost=CardCost(coins=5),
            stats=CardStats(actions=1, coins=2),
            types=[CardType.ACTION, CardType.ATTACK],
        )

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player
        for other in game_state.players:
            if other is player:
                continue

            def attack_target(target):
                if game_state.supply.get("Curse", 0) > 0:
                    game_state.supply["Curse"] -= 1
                    target.exile.append(get_card("Curse"))
                    game_state.notify_supply_removal("Curse")
                    return
                for curse in list(target.exile):
                    if curse.name == "Curse":
                        target.exile.remove(curse)
                        if curse in target.invested_exile:
                            target.invested_exile.remove(curse)
                        game_state.discard_card(target, curse)

            game_state.attack_player(
                other, attack_target, attacker=player, attack_card=self
            )
