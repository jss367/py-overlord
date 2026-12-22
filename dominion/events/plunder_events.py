"""Plunder Events.

The Plunder expansion ships 15 Events. ``Looting`` already exists as a
standalone module; this file covers the remaining 14.

Plunder Events implemented here: Bury, Avoid, Deliver, Peril, Rush, Foray,
Launch, Mirror, Prepare, Scrounge, Maelstrom, Invasion, Prosper, Journey.
Combined with ``Looting`` that yields 15 Plunder Events in the registry.
"""

from dominion.cards.base_card import CardCost

from .base_event import Event


class Bury(Event):
    """$1: +1 Buy. Take a card from your discard onto your Bury mat. When
    you next shuffle your deck, put your Bury mat on top of it."""

    def __init__(self):
        super().__init__("Bury", CardCost(coins=1))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1
        if not player.discard:
            return
        # Greedy: bury the most expensive non-Curse, non-Estate card.
        candidates = sorted(
            player.discard,
            key=lambda c: (c.is_victory or c.name == "Curse", -c.cost.coins),
        )
        pick = candidates[0]
        player.discard.remove(pick)
        player.bury_mat.append(pick)


class Avoid(Event):
    """$2: The next time you shuffle, set aside up to 3 cards before shuffling,
    then put them on top of your deck."""

    def __init__(self):
        super().__init__("Avoid", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        player.avoid_pending = max(player.avoid_pending, 1) + 0


class Deliver(Event):
    """$2: Set aside the next card you gain this turn. Put it into hand at
    start of next turn."""

    def __init__(self):
        super().__init__("Deliver", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        # Mark one pending Deliver "set aside next gain" trigger. The actual
        # set-aside happens in GameState.gain_card via the deliver_pending
        # counter; the card is moved to player.deliver_set_aside and placed
        # into hand at the start of the next turn. Each Deliver buy queues
        # exactly one gain, so multiple Delivers in a turn affect the next
        # N gains.
        player.deliver_pending_count = (
            getattr(player, "deliver_pending_count", 0) + 1
        )


class Peril(Event):
    """$2: You may trash an Action from your hand to gain a Loot."""

    def __init__(self):
        super().__init__("Peril", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        actions = [c for c in player.hand if game_state.is_action(c)]
        if not actions:
            return
        choose = getattr(player.ai, "choose_peril_action", None)
        pick = choose(game_state, player, list(actions)) if choose else min(
            actions, key=lambda c: (c.cost.coins, c.name)
        )
        if pick not in actions:
            return
        player.hand.remove(pick)
        game_state.trash_card(player, pick)
        game_state.gain_loot(player)


class Rush(Event):
    """$2: The next Action you play has its effect twice."""

    def __init__(self):
        super().__init__("Rush", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        game_state.rush_pending[id(player)] = (
            game_state.rush_pending.get(id(player), 0) + 1
        )


class Foray(Event):
    """$3: Discard and reveal three cards. Three different names earn Loot."""

    def __init__(self):
        super().__init__("Foray", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        # Discard as many as possible, even when the names cannot qualify.
        cheapest = sorted(player.hand, key=lambda c: (c.cost.coins, c.name))
        unique = {}
        for card in cheapest:
            unique.setdefault(card.name, card)
        chosen = list(unique.values())[:3]
        if len(chosen) < 3:
            chosen.extend([c for c in cheapest if c not in chosen][:3 - len(chosen)])
        game_state.reveal_cards(player, chosen)
        for card in chosen:
            player.hand.remove(card)
        game_state.discard_cards(player, chosen)
        if len({card.name for card in chosen}) == 3:
            game_state.gain_loot(player)


class Launch(Event):
    """$3: Once per turn. +1 Card +1 Action +1 Buy."""

    def __init__(self):
        super().__init__("Launch", CardCost(coins=3))

    def may_be_bought(self, game_state, player) -> bool:
        return not getattr(player, "launch_used", False)

    def on_buy(self, game_state, player) -> None:
        player.launch_used = True
        game_state.draw_cards(player, 1)
        player.actions += 1
        player.buys += 1


class Mirror(Event):
    """$3: The next Action you gain this turn (other than via Mirror), gain another."""

    def __init__(self):
        super().__init__("Mirror", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        game_state.mirror_pending[id(player)] = (
            game_state.mirror_pending.get(id(player), 0) + 1
        )


class Prepare(Event):
    """$3: +1 Buy. Set aside up to 5 cards face down. Reveal at start of next turn
    and play them."""

    def __init__(self):
        super().__init__("Prepare", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1
        # Set aside up to 5 cards from hand, played at start of next turn via
        # patient_mat-style mechanic.
        n = min(5, len(player.hand))
        if n == 0:
            return
        # Greedy: take all if hand <=5, else take 5 most expensive.
        cards = sorted(player.hand, key=lambda c: -c.cost.coins)[:n]
        for card in cards:
            player.hand.remove(card)
            player.prepare_set_aside.append(card)
        # Convert prepare_set_aside to patient_mat style: reuse hasty
        # set_aside on the game state for next-turn play.
        game_state.hasty_set_aside.setdefault(id(player), []).extend(player.prepare_set_aside)
        player.prepare_set_aside = []


class Scrounge(Event):
    """$3: Trash a card; or gain an Estate from trash, then a card up to $5."""

    def __init__(self):
        super().__init__("Scrounge", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        from dominion.ai.gain_context import FreeGainContext

        estate = next((c for c in game_state.trash if c.name == "Estate"), None)
        mode = "gain" if estate is not None else "trash"
        hook = getattr(player.ai, "choose_scrounge_mode", None)
        if hook:
            mode = hook(game_state, player, estate is not None)
        if mode != "gain":
            if player.hand:
                choice = player.ai.choose_card_to_trash(game_state, list(player.hand))
                if choice not in player.hand:
                    choice = min(player.hand, key=lambda c: (c.cost.coins, c.name))
                player.hand.remove(choice)
                game_state.trash_card(player, choice)
            return
        if estate is None:
            return
        game_state.trash.remove(estate)
        game_state.gain_card(player, estate)
        candidates = [c for _, c, _ in game_state._iter_gainable_supply_cards()
                      if c.cost.coins <= 5 and not c.cost.potions and not c.cost.debt]
        if candidates:
            hook = getattr(player.ai, "choose_free_gain", None)
            choice = (
                hook(game_state, player, candidates,
                     FreeGainContext.build(game_state, player, "Scrounge"))
                if hook else None
            )
            if choice not in candidates:
                choice = max(candidates, key=lambda c: (c.cost.coins, c.name))
            game_state.supply[choice.name] -= 1
            game_state.gain_card(player, choice)


class Maelstrom(Event):
    """$4: Trash 3 cards from your hand. Each other player with 5+ cards trashes one."""

    def __init__(self):
        super().__init__("Maelstrom", CardCost(coins=4))

    def on_buy(self, game_state, player) -> None:
        # Trash 3 cards: greedy junk-first.
        if len(player.hand) >= 3:
            sorted_hand = sorted(
                player.hand,
                key=lambda c: (
                    -(1 if c.name == "Curse" else 0),
                    c.cost.coins,
                    c.name,
                ),
            )
            for card in sorted_hand[:3]:
                if card in player.hand:
                    player.hand.remove(card)
                    game_state.trash_card(player, card)
        # Each other player with 5+ trashes one.
        for other in game_state.players:
            if other is player:
                continue

            def attack(target):
                if len(target.hand) < 5:
                    return
                pick = min(target.hand, key=lambda c: (c.cost.coins, c.name))
                target.hand.remove(pick)
                game_state.trash_card(target, pick)

            game_state.attack_player(other, attack)


class Invasion(Event):
    """Optionally play an Attack, gain a Duchy, topdeck an Action and play a new Loot."""

    def __init__(self):
        super().__init__("Invasion", CardCost(coins=10))

    def on_buy(self, game_state, player) -> None:
        from dominion.cards.gain_decisions import choose_free_gain, gain_selected

        attacks = [c for c in player.hand if c.is_attack]
        if attacks:
            choice = player.ai.choose_action(game_state, attacks + [None])
            if choice in attacks:
                game_state.play_action_from_hand_indirectly(player, choice)
        game_state.gain_from_supply(player, "Duchy")
        actions = [card for _, card, _ in game_state._iter_gainable_supply_cards()
                   if game_state.is_action(card) and game_state.top_supply_card(card.name) == card.name]
        if actions:
            choice = choose_free_gain(game_state, player, actions, self.name)
            gain_selected(game_state, player, choice or actions[0], choices=actions,
                          source=self.name, destination="deck")
        game_state.gain_loot(player, play=True)


class Prosper(Event):
    """Gain a Loot, then any number of differently named Supply Treasures."""

    def __init__(self):
        super().__init__("Prosper", CardCost(coins=10))

    def on_buy(self, game_state, player) -> None:
        from dominion.ai.gain_context import FreeGainContext
        from dominion.cards.gain_decisions import gain_selected, resolve_gain

        game_state.gain_loot(player)
        taken = set()
        while True:
            choices = [card for _, card, _ in game_state._iter_gainable_supply_cards()
                       if card.name not in taken and game_state.is_treasure(card)
                       and game_state.top_supply_card(card.name) == card.name]
            if not choices:
                return
            context = FreeGainContext.build(game_state, player, self.name, mandatory=False)
            pick = player.ai.choose_free_gain(game_state, player, list(choices), context)
            choice = resolve_gain(pick, choices)
            if choice is None:
                return
            taken.add(choice.name)
            gain_selected(game_state, player, choice, choices=choices, source=self.name, context=context)


class Journey(Event):
    """$4: Once per turn. Don't discard your Action cards from play this turn.
    Take an extra turn after this one (but not a 3rd in a row)."""

    def __init__(self):
        super().__init__("Journey", CardCost(coins=4))

    def may_be_bought(self, game_state, player) -> bool:
        if getattr(player, "journey_used_this_turn", False):
            return False
        # "Not a 3rd in a row": refuse if the current turn is already an extra
        # turn from any source (Outpost, Journey, Seize the Day, etc.).
        # Mission's extra turn already blocks all buys via mission_no_buy_turn,
        # so it's covered earlier in the buy pipeline as well.
        if getattr(player, "took_extra_turn_last_turn", False):
            return False
        return True

    def on_buy(self, game_state, player) -> None:
        player.journey_used_this_turn = True
        player.journey_extra_turn_pending = True
        game_state.extra_turn = True


