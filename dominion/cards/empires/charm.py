from ..base_card import Card, CardCost, CardStats, CardType


class Charm(Card):
    """Take money and a Buy, or wait for the next gain this turn."""

    def __init__(self):
        super().__init__(
            name="Charm",
            cost=CardCost(coins=5),
            stats=CardStats(),
            types=[CardType.TREASURE],
        )

    def play_effect(self, game_state):
        player = game_state.current_player
        mode = player.ai.choose_charm_option(game_state, player, ["coins", "next_gain"])
        if mode == "next_gain":
            player.pending_charms.append(self)
        else:
            player.buys += 1
            player.coins += 2

    def resolve_gain(self, state, player, gained):
        from dominion.ai.gain_context import FreeGainContext
        from ..allies._rules import effective_cost
        from ..gain_decisions import gain_menu, gain_selected, resolve_gain

        # Earlier effects may have changed prices or exposed a new pile member.
        cost = effective_cost(state, gained)
        choices = [
            card
            for card in gain_menu(state, state.turn_player, cost)
            if card.name != gained.name and effective_cost(state, card) == cost
        ]
        if not choices:
            return
        context = FreeGainContext.build(
            state,
            player,
            self.name,
            mandatory=False,
            source_card=self,
            previous_gain=gained,
        )
        # The shared mandatory-gain fallback would turn a pass into a gain.
        pick = player.ai.choose_free_gain(state, player, list(choices), context)
        gain_selected(
            state,
            player,
            resolve_gain(pick, choices),
            choices=choices,
            source=self.name,
            context=context,
        )
