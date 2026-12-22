from dominion.cards.base_card import CardCost
from dominion.cards.registry import get_card
from .base_event import Event


HORSE_PILE_COUNT = 30


def ensure_horse_pile(game_state) -> None:
    """Ensure the shared Horse pile exists in the supply."""

    if "Horse" not in game_state.supply:
        game_state.supply["Horse"] = HORSE_PILE_COUNT
    # Horses are not in the Supply: gainers that scan ``supply`` (Workshop,
    # Armory, Artificer, ...) must never offer them.
    game_state.non_supply_pile_names.add("Horse")


class Desperation(Event):
    """+1 Buy, gain a Curse."""

    def __init__(self):
        super().__init__("Desperation", CardCost(coins=0))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1
        game_state.give_curse_to_player(player)


class Gamble(Event):
    """Refund the Buy and optionally play the revealed Action or Treasure."""

    def __init__(self):
        super().__init__("Gamble", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1
        if not player.deck and player.discard:
            player.shuffle_discard_into_deck()
        if not player.deck:
            return
        card = game_state.reveal_card(player, player.deck.pop())
        playable = game_state.is_action(card) or game_state.is_treasure(card)
        if not playable or not player.ai.should_play_gamble_card(game_state, player, card):
            game_state.discard_card(player, card)
            return
        player.in_play.append(card)
        if game_state.is_treasure(card):
            game_state.play_treasure_indirectly(player, card)
        else:
            game_state.play_action_indirectly(player, card)


class March(Event):
    """Play an Action from your discard pile."""

    def __init__(self):
        super().__init__("March", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        actions = [c for c in player.discard if game_state.is_action(c)]
        if not actions:
            return
        choice = player.ai.choose_action(game_state, actions + [None])
        if choice:
            player.discard.remove(choice)
            player.in_play.append(choice)
            choice.on_play(game_state)
            game_state.fire_ally_play_hooks(player, choice)


class Toil(Event):
    """Play an Action from your hand."""

    def __init__(self):
        super().__init__("Toil", CardCost(coins=4))

    def on_buy(self, game_state, player) -> None:
        actions = [c for c in player.hand if game_state.is_action(c)]
        if not actions:
            return
        choice = player.ai.choose_action(game_state, actions + [None])
        if choice:
            player.hand.remove(choice)
            player.in_play.append(choice)
            choice.on_play(game_state)
            game_state.fire_ally_play_hooks(player, choice)


class Enhance(Event):
    """Trash a non-Victory card to gain one costing up to 2 more."""

    def __init__(self):
        super().__init__("Enhance", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        if not player.hand:
            return
        card = player.ai.choose_card_to_trash(game_state, player.hand + [None])
        if not card or card.is_victory:
            return
        player.hand.remove(card)
        game_state.trash_card(player, card)
        max_cost = card.cost.coins + 2
        affordable = [
            name
            for name, count in game_state.supply.items()
            if count > 0 and get_card(name).cost.coins <= max_cost
        ]
        if affordable:
            affordable.sort(key=lambda name: (get_card(name).cost.coins, name), reverse=True)
            gain = get_card(affordable[0])
            game_state.supply[gain.name] -= 1
            game_state.gain_card(player, gain)


class Delay(Event):
    """Set aside a card to take next turn."""

    def __init__(self):
        super().__init__("Delay", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        if not player.hand:
            return
        choice = player.ai.choose_action(game_state, player.hand + [None])
        if choice:
            player.hand.remove(choice)
            player.delayed_cards.append(choice)


class SeizeTheDay(Event):
    """Take an extra turn (once per game)."""

    def __init__(self):
        super().__init__("Seize the Day", CardCost(coins=4))

    def may_be_bought(self, game_state, player) -> bool:
        return not player.seize_the_day_used

    def on_buy(self, game_state, player) -> None:
        player.seize_the_day_used = True
        player.turns_taken += 1
        game_state.extra_turn = True


class Ride(Event):
    """+1 Buy, gain a Horse if available."""

    def __init__(self):
        super().__init__("Ride", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1

        try:
            horse = get_card("Horse")
        except ValueError:
            return

        ensure_horse_pile(game_state)
        if game_state.supply.get("Horse", 0) > 0:
            game_state.supply["Horse"] -= 1

        game_state.gain_card(player, horse)


class Banish(Event):
    """Exile any number of cards with the same name from your hand."""

    def __init__(self):
        super().__init__("Banish", CardCost(coins=4))

    def on_buy(self, game_state, player) -> None:
        if not player.hand:
            return

        grouped: dict[str, list] = {}
        for card in player.hand:
            grouped.setdefault(card.name, []).append(card)

        # Choose the card name with the most copies to provide a reasonable default
        target_name = max(grouped.items(), key=lambda item: (len(item[1]), item[0]))[0]
        to_exile = grouped[target_name]

        for card in to_exile:
            player.hand.remove(card)
            player.exile.append(card)


class Bargain(Event):
    """Gain a non-Victory costing up to 5; other players gain Horses."""

    def __init__(self):
        super().__init__("Bargain", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        supply_cards = []
        for name, count in game_state.supply.items():
            if count <= 0:
                continue
            card = get_card(name)
            if not card.is_victory and card.cost.coins <= 5:
                supply_cards.append(card)

        if supply_cards:
            supply_cards.sort(key=lambda c: (c.cost.coins, c.name), reverse=True)
            gain = supply_cards[0]
            game_state.supply[gain.name] -= 1
            game_state.gain_card(player, gain)

        ensure_horse_pile(game_state)
        for other in game_state.players:
            if other is player:
                continue
            if game_state.supply.get("Horse", 0) <= 0:
                break
            game_state.supply["Horse"] -= 1
            horse = get_card("Horse")
            game_state.gain_card(other, horse)


class Invest(Event):
    """Exile an Action card from the Supply; others draw when they gain it."""

    def __init__(self):
        super().__init__("Invest", CardCost(coins=4))

    def on_buy(self, game_state, player) -> None:
        available = []
        for name, count in game_state.supply.items():
            if count <= 0:
                continue
            card = get_card(name)
            if game_state.is_action(card):
                available.append(card)

        if not available:
            return

        chosen = player.ai.choose_card_to_invest(game_state, player, available)
        if chosen is None or chosen.name not in {c.name for c in available}:
            return
        chosen = next(c for c in available if c.name == chosen.name)
        game_state.supply[chosen.name] -= 1
        player.exile.append(chosen)
        player.invested_exile.append(chosen)
        game_state.notify_supply_removal(chosen.name)
        game_state.notify_invest(chosen.name, player)


class Populate(Event):
    """Gain one of each Action card from the Supply."""

    def __init__(self):
        super().__init__("Populate", CardCost(coins=10))

    def on_buy(self, game_state, player) -> None:
        action_names = []
        for name, count in game_state.supply.items():
            if count <= 0:
                continue
            card = get_card(name)
            if game_state.is_action(card):
                action_names.append(name)

        for name in action_names:
            if game_state.supply.get(name, 0) <= 0:
                continue
            game_state.supply[name] -= 1
            gained = get_card(name)
            game_state.gain_card(player, gained)


class Stampede(Event):
    """Gain 5 Horses if your hand is empty."""

    def __init__(self):
        super().__init__("Stampede", CardCost(coins=5))

    def may_be_bought(self, game_state, player) -> bool:
        return len(player.hand) == 0

    def on_buy(self, game_state, player) -> None:
        ensure_horse_pile(game_state)
        for _ in range(5):
            if game_state.supply.get("Horse", 0) <= 0:
                break
            game_state.supply["Horse"] -= 1
            horse = get_card("Horse")
            game_state.gain_card(player, horse)


class Pursue(Event):
    """+1 Buy. Name a card. Reveal top 4 cards. Discard the matches; put back
    the rest in any order.
    """

    def __init__(self):
        super().__init__("Pursue", CardCost(coins=2))

    def on_buy(self, game_state, player) -> None:
        player.buys += 1
        # Choose a name to pursue. Default: the most-frequent card name in the
        # rest of the deck (so we discard junk to thin), or "Curse".
        named = player.ai.choose_name_for_pursue(game_state, player)
        revealed = []
        for _ in range(4):
            if not player.deck and player.discard:
                player.shuffle_discard_into_deck()
            if not player.deck:
                break
            revealed.append(game_state.reveal_card(player, player.deck.pop()))
        for card in revealed:
            if card.name == named:
                game_state.discard_card(player, card)
        # Put back non-matches in some order; AI may sort them. Default: as-is.
        leftovers = [c for c in revealed if c.name != named]
        for card in leftovers:
            player.deck.append(card)


class Commerce(Event):
    """Gain a Gold per differently-named card you've gained this turn."""

    def __init__(self):
        super().__init__("Commerce", CardCost(coins=5))

    def on_buy(self, game_state, player) -> None:
        unique_names = set(getattr(player, "gained_cards_this_turn", []))
        for _ in unique_names:
            if game_state.supply.get("Gold", 0) <= 0:
                break
            game_state.supply["Gold"] -= 1
            game_state.gain_card(player, get_card("Gold"))


class Demand(Event):
    """Gain a Horse and a card costing up to $4, both onto your deck."""

    def __init__(self):
        super().__init__("Demand", CardCost(coins=5))

    def on_buy(self, game_state, player) -> None:
        ensure_horse_pile(game_state)
        if game_state.supply.get("Horse", 0) > 0:
            game_state.supply["Horse"] -= 1
            game_state.gain_card(player, get_card("Horse"), to_deck=True)

        candidates = []
        for name, count in game_state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins <= 4 and card.cost.potions == 0:
                candidates.append(card)
        if not candidates:
            return
        choice = player.ai.choose_buy(game_state, candidates + [None])
        if choice is None:
            choice = max(candidates, key=lambda c: (c.cost.coins, c.name))
        if game_state.supply.get(choice.name, 0) <= 0:
            return
        game_state.supply[choice.name] -= 1
        game_state.gain_card(player, choice, to_deck=True)


class Reap(Event):
    """Gain a Gold. Set it aside. Play it at start of next turn."""

    def __init__(self):
        super().__init__("Reap", CardCost(coins=7))

    def on_buy(self, game_state, player) -> None:
        if game_state.supply.get("Gold", 0) <= 0:
            return
        game_state.supply["Gold"] -= 1
        gold = get_card("Gold")
        # Reap is a gain, so Cutthroat, Charm and pile depletion all apply.
        game_state.gain_card(player, gold, to_zone=player.pending_gain_set_aside)
        if gold in player.pending_gain_set_aside:
            player.pending_gain_set_aside.remove(gold)
            player.reap_set_aside.append(gold)


class Enclave(Event):
    """Gain a Gold. Exile a Duchy from the Supply."""

    def __init__(self):
        super().__init__("Enclave", CardCost(coins=8))

    def on_buy(self, game_state, player) -> None:
        if game_state.supply.get("Gold", 0) > 0:
            game_state.supply["Gold"] -= 1
            game_state.gain_card(player, get_card("Gold"))
        if game_state.supply.get("Duchy", 0) > 0:
            game_state.supply["Duchy"] -= 1
            player.exile.append(get_card("Duchy"))
            game_state.notify_supply_removal("Duchy")


class Alliance(Event):
    """Gain a Province, a Duchy, an Estate, a Gold, a Silver, and a Copper."""

    def __init__(self):
        super().__init__("Alliance", CardCost(coins=10))

    def on_buy(self, game_state, player) -> None:
        for name in ("Province", "Duchy", "Estate", "Gold", "Silver", "Copper"):
            if game_state.supply.get(name, 0) <= 0:
                continue
            game_state.supply[name] -= 1
            game_state.gain_card(player, get_card(name))


class Transport(Event):
    """Move an Action to or from Exile."""

    def __init__(self):
        super().__init__("Transport", CardCost(coins=3))

    def on_buy(self, game_state, player) -> None:
        exiled_actions = [card for card in player.exile if game_state.is_action(card)]
        if exiled_actions:
            card = exiled_actions[0]
            player.exile.remove(card)
            if card in player.invested_exile:
                player.invested_exile.remove(card)
            player.deck.append(card)
            return

        available = []
        for name, count in game_state.supply.items():
            if count <= 0:
                continue
            card = get_card(name)
            if game_state.is_action(card):
                available.append(card)

        if not available:
            return

        available.sort(key=lambda c: (c.cost.coins, c.name), reverse=True)
        chosen = available[0]
        game_state.supply[chosen.name] -= 1
        player.exile.append(chosen)
        game_state.notify_supply_removal(chosen.name)
