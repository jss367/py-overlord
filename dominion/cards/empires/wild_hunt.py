from ..base_card import Card, CardCost, CardStats, CardType


class WildHunt(Card):
    def __init__(self):
        super().__init__(
            name="Wild Hunt",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.GATHERING],
        )

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player
        options = ["draw", "estate"]
        choice = player.ai.choose_wild_hunt_option(game_state, player, options)
        if choice not in options:
            choice = "draw"

        from ..allies._rules import select_modes

        def resolve(choice):
            if choice == "draw":
                game_state.draw_cards(player, 3)
                game_state.wild_hunt_pile_tokens += 1
                return

            if game_state.supply.get("Estate", 0) <= 0:
                return

            game_state.supply["Estate"] -= 1
            gained_estates = []
            game_state.gain_card(player, get_card("Estate"), gain_observer=gained_estates.append)

            if gained_estates:
                player.vp_tokens += game_state.wild_hunt_pile_tokens
                game_state.wild_hunt_pile_tokens = 0

        for choice in select_modes(game_state, player, self, options, [choice]):
            resolve(choice)
