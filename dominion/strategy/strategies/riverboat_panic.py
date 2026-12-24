"""Two-player plans for Riverboat with Gold Mine, Panic and Continue."""

from collections import Counter

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule


def _menu(cards):
    return {c.name: c for c in cards if c}


def _pick(menu, *names):
    return next((menu[name] for name in names if name in menu), None)


def _cash(player):
    return (
        player.coins
        + player.coin_tokens
        - player.debt
        + sum(c.stats.coins for c in player.hand if c.is_treasure)
    )


def _panic(state):
    return state.prophecy and state.prophecy.name == "Panic" and state.prophecy.is_active


class RiverboatPanic(EnhancedStrategy):
    def __init__(
        self,
        *,
        build=("Soothsayer", "Butcher", "Plaza", "Soothsayer", "Butcher", "Plaza"),
        opening="Plaza",
        three="Silver",
        two=None,
        mason=7,
        green=1,
        duchy=4,
        estate=2,
        copper=4,
        keep=4,
        mine="early",
        upgrade="late",
        attack=True,
        rescue=False,
        conserve=True,
        silvers=3,
        gold=0,
        finish=0,
        order="draw",
        pass_shrine=False,
        shrine_gain="build",
    ):
        settings = {k: v for k, v in locals().items() if k not in {"self", "__class__"}}
        super().__init__()
        self.params = settings
        self.name = "Riverboat and Panic"
        self.description = "Use Soothsayer to supply Gold for Butcher upgrades."
        self.landscapes = ["Continue"]
        actions = list(dict.fromkeys([*build, opening, three, two]))
        actions = [a for a in actions if a and a not in ("Silver", "Gold")]
        if (mason or finish) and "Stonemason" not in actions:
            actions.append("Stonemason")
        self.action_priority = [PriorityRule(n) for n in actions]
        self.gain_priority = [
            PriorityRule(n) for n in ("Province", "Duchy", "Estate", *actions, "Gold", "Silver")
        ]

    def _build(self, menu, counts):
        """The nth mention requests the nth copy. Skip unavailable cards."""
        seen = Counter()
        for name in self.params["build"]:
            seen[name] += 1
            if name in menu and counts.get(name, 0) < seen[name]:
                return menu[name]
        return None

    def choose_gain(self, state, player, choices):
        """Open River Shrine and Silver or take Soothsayer on a $5 split.
        Take Provinces at $8, Duchies with four Provinces left and Estates
        with three. Otherwise take the first missing, affordable build target.
        Pass on filler if River Shrine will grant a cleanup gain."""
        menu = _menu(choices)
        p = self.params
        left = state.supply.get("Province", 8)
        coins = player.coins + player.coin_tokens
        turn = player.turns_taken
        counts = Counter(c.name for c in player.all_cards())
        if state.phase == "cleanup":
            if left <= p["estate"] and "Estate" in menu:
                return menu["Estate"]
            if p["shrine_gain"] == "silver" and "Silver" in menu:
                return menu["Silver"]
            return self._build(menu, counts) or _pick(menu, "Silver", "Plaza", "Estate", "Copper")
        if turn <= 2:
            name = {2: p["two"], 3: p["three"], 4: p["opening"]}.get(coins)
            if name in menu:
                return menu[name]
        if (turn >= p["green"] or left <= 5) and "Province" in menu:
            return menu["Province"]
        if self._finish(state, player) and "Continue" in menu:
            return menu["Continue"]
        if left <= p["duchy"] and "Duchy" in menu:
            return menu["Duchy"]
        if left <= p["estate"] and "Estate" in menu:
            return menu["Estate"]
        if (
            p["rescue"]
            and "Continue" in menu
            and "Butcher" in _menu(player.hand)
            and "Gold" in _menu(player.hand)
            and left <= 2
        ):
            return menu["Continue"]
        target = self._build(menu, counts)
        if p["mason"] and coins >= p["mason"] and "Stonemason" in menu:
            price = min(coins - 2, 5)
            if any(
                c.is_action
                and c.cost.coins == price
                and c.name in p["build"]
                and counts[c.name] < p["build"].count(c.name)
                for c in menu.values()
                if not getattr(c, "is_event", False)
            ):
                return menu["Stonemason"]
        if counts["Soothsayer"] and counts["Gold"] < p["gold"] and "Gold" in menu:
            return menu["Gold"]
        if target:
            return target
        if "Gold" in menu:
            return menu["Gold"]
        if (
            p["pass_shrine"]
            and not player.cards_gained_this_buy_phase
            and "River Shrine" in _menu(player.in_play)
        ):
            return None
        if "Silver" in menu and counts["Silver"] < p["silvers"]:
            return menu["Silver"]
        if _panic(state) and counts["Copper"] < p["copper"]:
            return menu.get("Copper")
        return None

    def choose_action(self, state, player, choices):
        """Lead with Plaza. When Ronin can refill the hand, spend a spare Action
        on Soothsayer or River Shrine first. On the last Action, the selected
        strategy favors Butcher, Soothsayer, River Shrine, then Ronin."""
        menu = _menu(choices)
        draw = len(player.deck) + len(player.discard)
        hand = _menu(player.hand)
        if "Plaza" in menu or "Poet" in menu:
            return _pick(menu, "Plaza", "Poet")
        if "Rice Broker" in menu and self._broker(hand):
            return menu["Rice Broker"]
        if (
            "Stonemason" in menu
            and "Gold" in hand
            and state.supply.get("Duchy", 0) >= 2
            and state.supply.get("Province", 8) <= self.params["duchy"]
            and _cash(player) < 8
        ):
            return menu["Stonemason"]
        if self.params["order"] != "draw" and "Ronin" in menu and draw:
            # Soothsayer gains a Gold into the discard before Ronin can shuffle it.
            if player.actions > 1 and "Soothsayer" in menu:
                return menu["Soothsayer"]
            if player.actions > 1 and "River Shrine" in menu:
                return menu["River Shrine"]
            if (
                self.params["order"] == "race"
                and player.actions == 1
                and state.supply.get("Province", 8) <= 5
                and "Butcher" not in menu
                and 3 <= _cash(player) < 8
                and len(player.hand) <= 6
            ):
                return menu["Ronin"]
        if player.actions > 1:
            if "Ronin" in menu and len(player.hand) <= 5 and draw:
                return menu["Ronin"]
            if "Imperial Envoy" in menu and draw >= 3:
                return menu["Imperial Envoy"]
        if "Soothsayer" in menu and self.params["attack"] and _cash(player) < 6:
            return menu["Soothsayer"]
        play = _pick(menu, "Butcher", "Soothsayer", "River Shrine", "Riverboat")
        if play:
            return play
        if "Ronin" in menu and len(player.hand) <= 7 and draw:
            return menu["Ronin"]
        if "Imperial Envoy" in menu and draw >= 3 and _cash(player) < 8:
            return menu["Imperial Envoy"]
        return None

    def _finish(self, state, player):
        """Save Gold to turn into two Duchies via Continue and Stonemason."""
        return (
            self.params["finish"]
            and state.supply.get("Province", 8) <= self.params["finish"]
            and state.supply.get("Duchy", 0) >= 2
            and state.supply.get("Stonemason")
            and not player.debt
            and not player.continue_used_this_turn
            and "Gold" in _menu(player.hand)
            and _cash(player) < 8
            and any(e.name == "Continue" for e in state.events)
        )

    def choose_treasure(self, state, player, choices):
        """After Panic, preserve Treasures when they do not reach a purchase."""
        if self._finish(state, player):
            return _pick(_menu(choices), "Silver", "Copper")
        if self.params["conserve"] and _panic(state):
            total = _cash(player)
            paid = player.coins + player.coin_tokens - player.debt
            goal = next((n for n in (16, 13, 10, 8, 7, 6, 5, 4, 3, 2) if total >= n), 0)
            if paid >= goal and (paid >= 5 or state.supply["Province"] <= 2):
                return None
            if total < 5 and state.supply["Province"] > 2 and not player.debt:
                return None
        return _pick(_menu(choices), "Gold", "Silver", "Copper")

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        """Bank a Copper with Plaza. Keep Silver and Gold for spending or upgrades."""
        if reason == "plaza":
            return [c for c in choices if c.name == "Copper"][:1]
        return choices[:count]

    def should_take_gold_mine_gold(self, state, player):
        """In the selective Riverboat opening, take Gold through turn seven only before Panic and below $5."""
        rule = self.params["mine"]
        return rule == "always" or (
            rule == "early" and not _panic(state) and player.turns_taken <= 7 and _cash(player) < 5
        )

    def choose_continue_target(self, state, player, choices):
        """Gain Stonemason to turn a saved Gold into two Duchies, or Plaza to play a stranded Butcher."""
        menu = _menu(choices)
        if (
            self.params["finish"]
            and "Gold" in _menu(player.hand)
            and state.supply.get("Duchy", 0) >= 2
        ):
            return menu.get("Stonemason")
        return _pick(menu, "Plaza", "Poet", "Riverboat", "River Shrine")

    @staticmethod
    def _broker(hand):
        return _pick(hand, "Stonemason", "River Shrine", "Copper", "Curse", "Estate")

    def choose_trash(self, state, player, choices):
        """Spend Gold on Stonemason. River Shrine removes Curses and early Estates. Rice Broker can consume a spare Action for draw."""
        hand = _menu(choices)
        if None not in choices:
            if player.in_play and player.in_play[-1].name == "Stonemason":
                return hand.get("Gold")
            return self._broker(hand)
        if state.supply.get("Province", 8) <= 3:
            return hand.get("Curse")
        trash = _pick(hand, "Curse", "Estate", "Stonemason")
        if trash:
            return trash
        if player.count("Copper") > self.params["keep"] and _cash(player) != 5:
            return hand.get("Copper")
        return None

    def choose_butcher_trash(self, state, player, choices):
        """Check whether upgrading would consume a Province buy."""
        rule = self.params["upgrade"]
        if rule == "never":
            return None
        hand = _menu(choices)
        left = state.supply.get("Province", 8)
        money = _cash(player)
        for name in (
            "Gold",
            "Imperial Envoy",
            "Ronin",
            "Rice Broker",
            "Soothsayer",
            "Butcher",
            "River Shrine",
            "Poet",
            "Plaza",
            "Riverboat",
            "Silver",
            "Estate",
        ):
            card = hand.get(name)
            if not card:
                continue
            cost = 8 - card.cost.coins
            if not left or cost > player.coin_tokens:
                continue
            after = money - cost - card.stats.coins
            if (
                left <= 3
                or after >= 8
                or (
                    money < 8
                    and (rule == "early" or _panic(state) or left <= 6 or player.turns_taken >= 10)
                )
            ):
                return card
        if left <= self.params["duchy"] and state.supply.get("Duchy"):
            for name in (
                "Imperial Envoy",
                "Ronin",
                "Rice Broker",
                "Soothsayer",
                "River Shrine",
                "Poet",
                "Riverboat",
                "Silver",
                "Estate",
            ):
                card = hand.get(name)
                if card and card.cost.coins + player.coin_tokens >= 5 and money < 8:
                    return card
        if rule == "estate" and money < 8 and left > 4:
            return _pick(hand, "Stonemason", "Estate", "Curse")
        if rule == "build" and money < 8 and left > 4:
            return _pick(hand, "Stonemason", "Estate", "Riverboat", "Silver")
        return None

    def choose_free_gain(self, state, player, choices, context):
        """Take a legal Province, then a late Duchy. For each building gain, check the remaining targets again after the previous gain."""
        menu = _menu(choices)
        if "Province" in menu:
            return menu["Province"]
        if "Duchy" in menu and state.supply.get("Province", 8) <= self.params["duchy"]:
            return menu["Duchy"]
        if context.source == "Butcher" and self.params["upgrade"] == "estate":
            choice = _pick(menu, "Soothsayer", "Plaza", "Silver", "Estate")
            if choice:
                return choice
        return self._build(menu, context.owned_counts) or _pick(
            menu, "Soothsayer", "Plaza", "Silver", "Estate", "Copper"
        )


def create_soothsayer_ronin() -> EnhancedStrategy:
    """Selected before the fresh two-seat comparisons in search_riverboat_panic."""
    strategy = RiverboatPanic(
        build=("Soothsayer", "River Shrine", "Ronin", "Soothsayer", "Plaza", "Butcher", "Plaza"),
        opening="River Shrine",
        silvers=5,
        finish=1,
        duchy=4,
        estate=3,
        mason=0,
        order="sooth",
        attack=False,
        pass_shrine=True,
        copper=2,
    )
    strategy.name = "Soothsayer and Ronin"
    strategy.description = (
        "Open River Shrine and Silver. Draw to seven with Ronin, supply Gold "
        "with two Soothsayers and finish with Butcher or Continue."
    )
    return strategy


PLAZA_ALTERNATIVES = ("Plaza", "Gold", "Butcher", "Second Soothsayer")


class DoublePlazaPlan(RiverboatPanic):
    """Keep the first Soothsayer and Ronin ahead of the $6 overpay."""

    def __init__(self, *, six=PLAZA_ALTERNATIVES, single=True, **settings):
        super().__init__(**settings)
        self.params.update(six=six, single=single)

    def choose_gain(self, state, player, choices):
        """With exactly $6, consider replacing a lower-priority buy with two Plazas."""
        target = super().choose_gain(state, player, choices)
        if (
            self.params["six"]
            and target
            and state.phase == "buy"
            and player.coins + player.coin_tokens == 6
            and state.supply.get("Plaza", 0) >= 2
            and (not self.params["single"] or not player.count("Stonemason"))
        ):
            name = target.name
            if name == "Soothsayer" and player.count("Soothsayer"):
                name = "Second Soothsayer"
            if name in self.params["six"]:
                return _menu(choices).get("Stonemason", target)
        return target

    def choose_free_gain(self, state, player, choices, context):
        """For a $4 overpayment, choose Plaza for each of the two gains."""
        if self.params["six"] and context.source == "Stonemason" and context.sacrificed is None:
            plaza = _menu(choices).get("Plaza")
            if plaza:
                return plaza
        return super().choose_free_gain(state, player, choices, context)


def create_soothsayer_ronin_double_plaza() -> EnhancedStrategy:
    """The selective $6 follow-up to the original Soothsayer and Ronin plan."""
    strategy = DoublePlazaPlan(**create_soothsayer_ronin().strategy_parameters())
    strategy.name = "Soothsayer and Ronin with Double Plaza"
    strategy.description = (
        "After Soothsayer, River Shrine and Ronin, spend $6 on Stonemason and two Plazas "
        "if you lack Stonemason and are still building. Save Gold for two Duchies."
    )
    return strategy
