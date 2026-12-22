from ..base_card import Card, CardCost, CardStats, CardType


class Coronet(Card):
    def __init__(self):
        super().__init__(
            name="Coronet",
            cost=CardCost(coins=0),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.TREASURE, CardType.REWARD],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        from ..allies._rules import retain_multiplier

        player = game_state.current_player
        actions = [c for c in player.hand if game_state.is_action(c) and CardType.REWARD not in c.types]
        action = player.ai.choose_action(game_state, actions + [None]) if actions else None
        if action in actions and game_state.move_card_from_hand_to_play(player, action):
            for _ in range(2):
                if not game_state.play_action_indirectly(player, action, blocked_return_zone=player.hand):
                    break
            retain_multiplier(player, self, action)

        # Draws from the Action are available for the second choice.
        treasures = [c for c in player.hand if game_state.is_treasure(c) and CardType.REWARD not in c.types]
        treasure = player.ai.choose_treasure(game_state, treasures + [None]) if treasures else None
        if treasure in treasures and game_state.move_card_from_hand_to_play(player, treasure):
            for _ in range(2):
                treasure.on_play(game_state)
                game_state.fire_ally_play_hooks(player, treasure)
            retain_multiplier(player, self, treasure)


class Demesne(Card):
    def __init__(self):
        super().__init__(
            name="Demesne",
            cost=CardCost(coins=0),
            stats=CardStats(actions=2, buys=2),
            types=[CardType.ACTION, CardType.REWARD, CardType.VICTORY],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        from ..registry import get_card

        if game_state.supply.get("Gold", 0) > 0:
            game_state.supply["Gold"] -= 1
            game_state.gain_card(player, get_card("Gold"))

    def get_victory_points(self, player):
        return player.count_in_deck("Gold")


class Housecarl(Card):
    def __init__(self):
        super().__init__(
            name="Housecarl",
            cost=CardCost(coins=0),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.REWARD],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        names = {c.name for c in player.in_play if game_state.is_action(c)}
        game_state.draw_cards(player, len(names))


class HugeTurnip(Card):
    def __init__(self):
        super().__init__(
            name="Huge Turnip",
            cost=CardCost(coins=0),
            stats=CardStats(),
            types=[CardType.TREASURE, CardType.REWARD],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        player.coin_tokens += 2
        player.coins += player.coin_tokens


class Renown(Card):
    def __init__(self):
        super().__init__(
            name="Renown",
            cost=CardCost(coins=0),
            stats=CardStats(buys=1),
            types=[CardType.ACTION, CardType.REWARD],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        player = game_state.current_player
        player.cost_reduction += 2


class Courser(Card):
    """Choose two: +2 Cards; +2 Actions; +$2; gain 4 Silvers. The choices
    must be different. (Cornucopia & Guilds 2E Joust Reward.)"""

    OPTIONS = ("cards", "actions", "coins", "silvers")

    def __init__(self):
        super().__init__(
            name="Courser",
            cost=CardCost(coins=0),
            stats=CardStats(),
            types=[CardType.ACTION, CardType.REWARD],
        )

    def may_be_bought(self, game_state) -> bool:
        return False

    def play_effect(self, game_state):
        from ..registry import get_card

        player = game_state.current_player
        chooser = getattr(player.ai, "choose_courser_options", None)
        if chooser is None:
            chosen = {"cards", "actions"}
        else:
            raw = list(chooser(game_state, player, list(self.OPTIONS)))
            chosen = set()
            for opt in raw:
                if opt in self.OPTIONS and opt not in chosen:
                    chosen.add(opt)
                if len(chosen) == 2:
                    break
            # Fill any missing picks (AI returned fewer than 2 distinct
            # valid options) with the first remaining options in printed
            # order. The choices must be different.
            for opt in self.OPTIONS:
                if len(chosen) == 2:
                    break
                chosen.add(opt)

        from ..allies._rules import select_modes

        chosen = select_modes(
            game_state,
            player,
            self,
            list(self.OPTIONS),
            [opt for opt in self.OPTIONS if opt in chosen],
            2,
        )

        # Resolve in printed order regardless of AI selection order.
        for opt in self.OPTIONS:
            if opt not in chosen:
                continue
            if opt == "cards":
                game_state.draw_cards(player, 2)
            elif opt == "actions":
                player.actions += 2
            elif opt == "coins":
                player.coins += 2
            elif opt == "silvers":
                for _ in range(4):
                    if game_state.supply.get("Silver", 0) <= 0:
                        break
                    game_state.supply["Silver"] -= 1
                    game_state.gain_card(player, get_card("Silver"))
