from abc import ABC, abstractmethod
from typing import Optional

from dominion.cards.base_card import Card
from dominion.ai import tactical_defaults
from dominion.ai.gain_context import FreeGainContext
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState


class AI(ABC):
    """Base class for all AIs."""

    def choose_scrounge_mode(self, state, player, estate_available):
        hook = getattr(getattr(self, "strategy", None), "choose_scrounge_mode", None)
        if hook:
            return hook(state, player, estate_available)
        return "gain" if estate_available else "trash"

    def should_play_mining_road_treasure(self, state, player, card):
        hook = getattr(getattr(self, "strategy", None), "should_play_mining_road_treasure", None)
        return hook(state, player, card) if hook else True

    def choose_bauble_options(self, state, player, options, count):
        hook = getattr(getattr(self, "strategy", None), "choose_bauble_options", None)
        return hook(state, player, options, count) if hook else ["buy", "coin"]

    def choose_allies_option(self, state, player, reason, options, default):
        hook = getattr(getattr(self, "strategy", None), "choose_allies_option", None)
        return hook(state, player, reason, options, default) if hook else default

    def choose_card_modes(self, state, player, card, options, minimum, maximum, defaults):
        hook = getattr(getattr(self, "strategy", None), "choose_card_modes", None)
        return (
            hook(state, player, card, options, minimum, maximum, defaults)
            if hook
            else defaults
        )

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def choose_action(self, state: GameState, choices: list[Optional[Card]]) -> Optional[Card]:
        """Choose an action to play from available choices."""
        pass

    @abstractmethod
    def choose_treasure(self, state: GameState, choices: list[Optional[Card]]) -> Optional[Card]:
        """Choose a treasure to play from available choices."""
        pass

    @abstractmethod
    def choose_buy(self, state: GameState, choices: list[Optional[Card]]) -> Optional[Card]:
        """Choose a card to buy from available choices."""
        pass

    @abstractmethod
    def choose_card_to_trash(self, state: GameState, choices: list[Card]) -> Optional[Card]:
        """Choose a card to trash from available choices."""
        pass

    def choose_gain_effect(self, state, player, gained_card, choices):
        """Choose the next simultaneous gain effect from an owner-specific menu."""
        return choices[0] if choices else None

    def choose_free_gain(self, state, player, choices, context):
        # Reuse an adapter's selector, not the engine's purchase operation.
        # The effect already supplied a legal free-gain menu; coins and buys
        # must neither filter that menu nor be spent by this decision.
        return self.choose_buy(state, choices) if choices else None

    def choose_remodel_option(self, state, player, options):
        # Preserve existing AI trash decisions (including RL policy requests).
        # Only a physical member of the offered menu is authoritative.
        trash = self.choose_card_to_trash(state, [card for card, _ in options])
        for card, gains in options:
            if trash is card:
                return card, self.choose_free_gain(
                    state, player, gains,
                    FreeGainContext.build(state, player, "Remodel", sacrificed=card),
                )
        return tactical_defaults.choose_remodel_option(
            state, player, options, self.choose_free_gain
        )

    def choose_anvil_option(self, state, player, treasures, choices):
        # Compose the existing dedicated overrides. They remain authoritative
        # so older strategies can explicitly spend a valuable Treasure.
        target = self.choose_anvil_gain(state, player, choices)
        treasure = self.choose_anvil_treasure_to_discard(state, player, treasures)
        if target is None or treasure is None:
            return None, None
        # Direct adapters already supplied their policy through choose_buy /
        # choose_free_gain. A legal selection must not be vetoed by another
        # policy. GeneticAI applies its strategy tradeoff in its own hook.
        return treasure, target

    def choose_peril_action(self, state, player, actions):
        hook = getattr(getattr(self, "strategy", None), "choose_peril_action", None)
        return hook(state, player, actions) if hook else min(actions, key=lambda c: (c.cost.coins, c.name))

    def should_reveal_for_encampment(self, state, player):
        hook = getattr(getattr(self, "strategy", None), "should_reveal_for_encampment", None)
        return hook(state, player) if hook else True

    def should_discard_beggar(self, state, player, attacker, attack_card):
        hook = getattr(getattr(self, "strategy", None), "should_discard_beggar", None)
        return hook(state, player, attacker, attack_card) if hook else state.supply.get("Silver", 0) > 0

    def should_topdeck_with_tracker(self, state, player, gained_card):
        hook = getattr(getattr(self, "strategy", None), "should_topdeck_with_tracker", None)
        if hook:
            return hook(state, player, gained_card)
        return state.is_action(gained_card) or (state.is_treasure(gained_card) and gained_card.name != "Copper")

    def choose_charm_option(self, state: GameState, player: PlayerState, options: list[str]) -> str:
        """Select which of Charm's modes to use when played."""

        hook = getattr(getattr(self, "strategy", None), "choose_charm_option", None)
        return hook(state, player, options) if hook else "coins"

    def choose_cards_to_set_aside_for_cage(self, state, player, hand):
        """Hold low-value cards until the next Victory gain."""
        hook = getattr(getattr(self, "strategy", None), "choose_cards_to_set_aside_for_cage", None)
        if hook:
            return hook(state, player, hand)
        return [c for c in hand if c.name in {"Curse", "Estate", "Copper"}][:4]

    def choose_courier_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Choose a free discard play; return None to decline."""
        return tactical_defaults.choose_courier_target(player, choices)

    def choose_overlord_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        choice = self.choose_action(state, choices + [None])
        if choice is not None and choice.name in {card.name for card in choices}:
            return choice
        return tactical_defaults.choose_supply_action_target(state, player, choices)

    def choose_captain_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        """Select a mandatory supply play, independently of hand sequencing."""
        return tactical_defaults.choose_supply_action_target(state, player, choices)

    def choose_quartermaster_gain(self, state, player, choices: list[Card]) -> Optional[Card]:
        return self.choose_free_gain(state, player, choices,
            FreeGainContext.build(state, player, "Quartermaster", "quartermaster"))

    def quartermaster_take_all(self, state, player, mat: list[Card]) -> bool:
        return tactical_defaults.quartermaster_should_collect(state, player, mat)

    def should_trash_engineer_for_extra_gains(
        self, state: GameState, player: PlayerState, engineer: Card
    ) -> bool:
        """Decide whether to trash Engineer to gain one additional card.

        The default behaviour is conservative and keeps the Engineer in play,
        ensuring existing AIs retain their previous behaviour unless they
        explicitly opt in to the extra gains.
        """

        hook = getattr(getattr(self, "strategy", None), "should_trash_engineer_for_extra_gains", None)
        return hook(state, player, engineer) if hook else False

    def choose_mountain_pass_bid(
        self,
        state: GameState,
        player: PlayerState,
        province_gainer: PlayerState,
        minimum_bid: int,
        maximum_bid: int,
    ) -> Optional[int]:
        """Choose a Mountain Pass bid, or ``None`` to pass.

        Bids must be strictly higher than the current high bid and at most 40.
        The default keeps previous simulator behavior: the Province gainer
        bids 8 when available, while other players pass.
        """

        if player is province_gainer and minimum_bid <= 8 <= maximum_bid:
            return 8
        return None

    def choose_cards_for_coastal_haven(
        self, state: GameState, player: PlayerState, choices: list[Card], max_cards: int
    ) -> list[Card]:
        """Choose cards to keep with Coastal Haven.

        Default: keep Actions first, then valuable Treasures, preserving the
        simulator's previous heuristic while allowing any card to be selected
        by custom AIs.
        """

        priority = sorted(
            choices,
            key=lambda c: (
                -1 * c.is_action,
                -1 * (c.is_treasure and c.cost.coins >= 3),
                -c.cost.coins,
            ),
        )
        kept = []
        for card in priority:
            if len(kept) >= max_cards:
                break
            if card.is_action or (card.is_treasure and card.cost.coins >= 3):
                kept.append(card)
        return kept

    def should_reveal_moat(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to reveal Moat in response to an attack."""

        return True

    # ---- Nocturne hooks ----

    def choose_night(self, state: GameState, choices: list[Optional[Card]]) -> Optional[Card]:
        """Choose a Night card to play. Default: play every Night available."""

        for choice in choices:
            if choice is not None:
                return choice
        return None

    def choose_card_to_gain_up_to(
        self,
        state: GameState,
        player: PlayerState,
        choices: list[Card],
        max_cost: int,
    ) -> Optional[Card]:
        """Choose a card to gain costing up to ``max_cost``.

        Default heuristic: pick the most expensive option, then most-cards
        bonus, then alphabetic.
        """

        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_treasure_to_discard_for_earths_gift(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> Optional[Card]:
        """Choose a Treasure to discard for The Earth's Gift, or None to skip."""

        if not treasures:
            return None
        # Prefer the cheapest treasure (Copper) so we trade junk for value.
        return min(treasures, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_gain_to_hand(
        self, state: GameState, player: PlayerState, choices: list[Card], max_cost: int
    ) -> Optional[Card]:
        """Choose a card to gain to hand (Cobbler, Wish)."""

        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_card_to_gain_for_exorcist(
        self,
        state: GameState,
        player: PlayerState,
        trashed: Card,
        choices: list[Card],
    ) -> Optional[Card]:
        """Choose a cheaper card from the Exorcist Spirit piles."""

        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_action_to_play_twice_with_ghost(
        self, state: GameState, player: PlayerState, action: Card
    ) -> bool:
        """Confirm playing the Ghost-revealed Action card. Default True."""

        return True

    def choose_action_to_play_with_conclave(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose an action to play with Conclave (one not in play already)."""

        if not choices:
            return None
        hook = getattr(getattr(self, "strategy", None),
                       "choose_action_to_play_with_conclave", None)
        if hook is not None:
            choice = hook(state, player, choices)
            if choice in choices:
                return choice
        # Printed +Cards understates cards that draw from a custom effect, so
        # this default is only a fallback for strategies without a hook.
        return max(choices, key=lambda c: (c.stats.cards, c.cost.coins, c.name))

    def choose_imp_action(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose an Action to play with Imp (one with no copy already in play)."""

        if not choices:
            return None
        return max(choices, key=lambda c: (c.stats.cards, c.cost.coins, c.name))

    def choose_druid_boon(
        self, state: GameState, player: PlayerState, boons: list[str]
    ) -> Optional[str]:
        """Choose which of the three Druid Boons to receive."""

        if not boons:
            return None
        # Prefer Sea's/Sky's/Mountain's/etc. by name; default first.
        return boons[0]

    def should_exchange_changeling(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """When you gain a card costing $3+, may exchange it for a Changeling.

        Default: do not exchange.
        """

        return False

    def choose_action_to_play_from_trash(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Necromancer: choose an Action card from the trash to play."""

        if not choices:
            return None
        return max(choices, key=lambda c: (c.stats.cards, c.cost.coins, c.name))

    def choose_card_to_gain_for_zombie_mason(
        self, state: GameState, player: PlayerState, max_cost: int, choices: list[Card]
    ) -> Optional[Card]:
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_cards_to_trash_for_cemetery(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Cemetery: trash up to 4 cards from hand on gain."""

        # Default: trash up to 4 Curses/Estates/Coppers.
        junky = [c for c in choices if c.name in {"Curse", "Estate", "Copper"}]
        return junky[:4]

    def choose_cards_to_trash_for_monastery(
        self, state: GameState, player: PlayerState, choices: list[Card], count: int
    ) -> list[Card]:
        """Monastery: trash up to ``count`` cards (junk first)."""

        junky_priority = {"Curse": 0, "Copper": 1, "Estate": 2}
        ordered = sorted(
            choices,
            key=lambda c: (junky_priority.get(c.name, 99), c.cost.coins, c.name),
        )
        return ordered[:count]

    def should_play_pixie_for_boon(
        self, state: GameState, player: PlayerState, boon_name: str
    ) -> bool:
        """Pixie: trash the Pixie to receive the discarded Boon? Default True."""

        return True

    def should_pooka_trash_treasure(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> Optional[Card]:
        """Pooka: choose a Treasure (not Cursed Gold) to trash for +4 cards."""

        if not treasures:
            return None
        # Prefer cheapest Treasure (Copper before Silver).
        return min(treasures, key=lambda c: (c.cost.coins, c.name))

    def should_play_haunted_mirror_action_discard(
        self, state: GameState, player: PlayerState, actions: list[Card]
    ) -> Optional[Card]:
        """Haunted Mirror: discard an Action to gain a Ghost? Default cheapest."""

        if not actions:
            return None
        return min(actions, key=lambda c: (c.cost.coins, c.name))

    def should_play_night_watchman_now(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """When gained, Night Watchman may be played immediately. Default True."""

        return True

    def choose_cards_to_topdeck_or_discard(
        self,
        state: GameState,
        player: PlayerState,
        revealed: list[Card],
    ) -> tuple[list[Card], list[Card]]:
        """Night Watchman / The Sun's Gift: split into (discard, topdeck-order).

        Default: discard victory/curse cards, topdeck the rest cheapest-first.
        """

        discard = [c for c in revealed if c.is_victory or c.name == "Curse"]
        keep = [c for c in revealed if c not in discard]
        keep_sorted = sorted(keep, key=lambda c: (c.cost.coins, c.name))
        return discard, keep_sorted

    def choose_secret_cave_discards(
        self, state: GameState, player: PlayerState
    ) -> list[Card]:
        """Secret Cave: optionally discard 3 cards for +$3 next turn."""

        if len(player.hand) < 3:
            return []
        # Default: only discard if there are 3 junky cards available.
        junky = [c for c in player.hand if c.name in {"Copper", "Curse", "Estate"}]
        if len(junky) < 3:
            return []
        return junky[:3]

    def choose_shepherd_discards(
        self, state: GameState, player: PlayerState, victories: list[Card]
    ) -> list[Card]:
        """Shepherd: choose how many Victory cards to discard. Default: all."""

        return list(victories)

    def should_idol_attack(self, state: GameState, player: PlayerState) -> bool:
        """Idol on odd-count: receive a Boon (True) or skip. Default True."""

        return True

    def choose_card_to_discard_with_raider(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Raider attack: target chooses a card matching one in attacker's play."""

        if not choices:
            return None
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def should_play_werewolf_as_attack(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Werewolf is dual-mode based on phase; this is a hint only."""

        return False


    def should_play_vassal_action(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Decide whether to play the Action card revealed/discarded by Vassal.

        The default is to always play it — Vassal's bonus play is strictly
        free value (it doesn't consume an action) so there's no reason to
        skip a free Action. Strategies may override (e.g. to avoid playing
        a junk Action card like Necropolis).
        """
        return True

    def should_chancellor_discard_deck(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to put the deck into the discard pile via Chancellor.

        Default: discard the deck whenever it's reasonably large. The trigger
        of 5+ cards captures the case where reshuffling is genuinely useful.
        """
        return len(player.deck) >= 5

    def should_trash_copper_for_moneylender(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to trash a Copper for +$3 with Moneylender.

        Default: always trash, since +$3 is strictly better than +$1 from
        the Copper itself, and trashing a Copper thins the deck.
        """
        return True

    def choose_treasure_to_trash_with_bandit(
        self,
        state: GameState,
        attacker: PlayerState,
        target: PlayerState,
        treasures: list[Card],
    ) -> Card:
        """Pick which Treasure (other than Copper) the target trashes for Bandit.

        Default: trash the most valuable revealed Treasure (e.g. Gold > Silver).
        """
        return max(treasures, key=lambda c: (c.cost.coins, c.name))

    def choose_treasure_to_trash_with_thief(
        self,
        state: GameState,
        attacker: PlayerState,
        target: PlayerState,
        treasures: list[Card],
    ) -> Card:
        """Pick which Treasure the target trashes for Thief.

        Default: trash the most valuable revealed Treasure.
        """
        return max(treasures, key=lambda c: (c.cost.coins, c.name))

    def should_gain_thief_treasure(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Decide whether to keep a Treasure trashed by Thief.

        Default: keep anything more valuable than Copper.
        """
        return card.name != "Copper"

    def choose_topdeck_or_discard(
        self,
        state: GameState,
        chooser: PlayerState,
        target: PlayerState,
        revealed: Card,
        *,
        is_self: bool,
    ) -> bool:
        """Decide whether the revealed top card should be discarded.

        Used by Spy: ``chooser`` decides whether ``target`` discards their
        revealed top card or puts it back. Returns True to discard,
        False to topdeck.

        Default heuristic:
          - If the revealed card is junk (Curse, cheap Victory, Copper) and
            the target is the chooser themselves → discard it (drawing fresh).
          - If the target is an opponent → discard valuable cards (Action,
            Treasure of cost 3+) and keep their junk on top.
        """

        is_junk = (
            revealed.name == "Curse"
            or (revealed.is_victory and not revealed.is_action and revealed.cost.coins <= 2)
            or revealed.name == "Copper"
        )

        if is_self:
            return is_junk
        # Target is opponent: discard if not junk (waste their next draw).
        return not is_junk

    def should_play_guard_dog(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Decide whether to play Guard Dog in response to an attack."""

        return True

    def should_reveal_gold_for_legionary(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to reveal a Gold when playing Legionary."""

        return any(card.name == "Gold" for card in player.hand)

    def choose_gladiator_reveal_target(
        self, state: GameState, player: PlayerState
    ) -> Optional[Card]:
        """Select which card to reveal when playing Gladiator."""

        if not player.hand:
            return None

        return max(
            player.hand,
            key=lambda card: (card.cost.coins, card.stats.coins, card.name),
        )

    def should_reveal_matching_gladiator(
        self,
        state: GameState,
        player: PlayerState,
        card_name: str,
        opponent: PlayerState,
    ) -> bool:
        """Decide whether to reveal a matching card during a Gladiator duel."""

        return True

    def should_keep_library_action(self, state: GameState, player: PlayerState, card: Card) -> bool:
        """Decide whether to keep a drawn Action card while resolving Library."""

        return player.actions > 0

    def choose_cards_to_trash(self, state: GameState, choices: list[Card], count: int) -> list[Card]:
        """Select up to ``count`` cards to trash, defaulting to single picks."""

        remaining = list(choices)
        selected: list[Card] = []

        while remaining and len(selected) < count:
            choice = self.choose_card_to_trash(state, remaining)
            index = next((i for i, card in enumerate(remaining) if card is choice), None)
            if choice is None or index is None:
                break
            selected.append(remaining.pop(index))

        return selected

    def should_play_gamble_card(self, state, player, card):
        return True

    def choose_displace_exile(self, state, player, choices):
        return self.choose_card_to_exile_for_sanctuary(state, player, choices)

    def choose_camel_train_exile(self, state, player, choices):
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def should_discard_for_hunting_lodge(self, state, player):
        return sum(c.stats.coins for c in player.hand if state.is_treasure(c)) < 8

    def choose_animal_fair_payment(self, state, player, actions, can_pay_coins):
        """Choose an Action in hand to trash, or None to pay money."""
        hook = getattr(getattr(self, "strategy", None), "choose_animal_fair_payment", None)
        if hook:
            return hook(state, player, actions, can_pay_coins)
        if can_pay_coins:
            return None
        return min(actions, key=lambda card: (card.is_victory, state.get_card_cost(player, card)))

    def choose_black_market_treasure(self, state, player, choices, revealed):
        hook = getattr(getattr(self, "strategy", None), "choose_black_market_treasure", None)
        return hook(state, player, choices, revealed) if hook else self.choose_treasure(state, choices)

    def choose_black_market_purchase(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Select a card to buy from the Black Market reveal, if any."""

        hook = getattr(getattr(self, "strategy", None), "choose_black_market_purchase", None)
        if hook:
            return hook(state, player, choices)
        affordable = [card for card in choices if state.can_buy_from_black_market(player, card)]
        if not affordable:
            return None
        return max(affordable, key=lambda card: (card.cost.coins, card.name))

    def order_cards_for_black_market_bottom(
        self, state: GameState, player: PlayerState, cards: list[Card]
    ) -> list[Card]:
        """Return the order to return unbought Black Market cards."""

        return list(cards)

    def choose_envoy_discard(
        self, state: GameState, chooser: PlayerState, target: PlayerState, revealed: list[Card]
    ) -> Optional[Card]:
        """Select which card the next player should discard from Envoy."""

        if not revealed:
            return None
        return max(revealed, key=lambda card: (card.cost.coins, card.stats.cards, card.name))

    def choose_governor_option(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Choose which Governor mode to use."""

        if "upgrade" in options and any(card.name == "Curse" for card in player.hand):
            return "upgrade"
        if "gold" in options and state.supply.get("Gold", 0) > 0:
            return "gold"
        return options[0] if options else "cards"

    def choose_wild_hunt_option(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Select which Wild Hunt mode to use when played."""

        if "draw" in options:
            return "draw"
        return options[0] if options else "draw"

    def choose_prince_target(
        self, state: GameState, player: PlayerState, choices: list[Optional[Card]]
    ) -> Optional[Card]:
        """Select which Action to set aside with Prince."""
        hook = getattr(getattr(self, "strategy", None), "choose_prince_target", None)
        if hook:
            return hook(state, player, choices)

        actual_choices = [card for card in choices if card]
        if not actual_choices:
            return None
        return min(actual_choices, key=lambda card: (card.cost.coins, card.name))

    def should_play_avanto_from_sauna(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to continue the Sauna/Avanto chain from Sauna."""

        return True

    def should_play_sauna_from_avanto(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to continue the Sauna/Avanto chain from Avanto."""

        return True

    def choose_cards_to_set_aside_for_church(
        self, state: GameState, player: PlayerState, choices: list[Card], max_count: int
    ) -> list[Card]:
        """Choose which cards to set aside when playing Church."""

        if max_count <= 0:
            return []
        ordered = sorted(
            choices, key=lambda card: (card.is_action, card.cost.coins, card.name)
        )
        return ordered[:max_count]

    def choose_church_trash(
        self, state: GameState, player: PlayerState
    ) -> Optional[Card]:
        """Choose which card to trash after resolving Church."""

        priorities = ["Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for card in player.hand:
                if card.name == name:
                    return card
        return None

    def choose_archive_card(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Select which set-aside Archive card to add to hand at the start of turn."""

        if not choices:
            return None

        return choices[0]

    def choose_cards_to_discard(
        self,
        state: GameState,
        player: PlayerState,
        choices: list[Card],
        count: int,
        *,
        reason: Optional[str] = None,
    ) -> list[Card]:
        """Choose up to ``count`` cards to discard from ``choices``.

        Default heuristic discards dead cards before printed economy; live
        Action/Victory and Treasure/Victory hybrids remain useful.

        ``reason`` can be used by subclasses to tailor decisions (e.g. "torturer").
        """

        if reason == "torturer":
            return tactical_defaults.torturer_discards(state, player, choices, count)
        ordered = sorted(choices, key=tactical_defaults.discard_priority)
        return ordered[: max(0, min(count, len(ordered)))]

    def choose_card_to_delay(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Select a card to set aside for effects like Puzzle Box or Delay.

        The default behaviour mirrors previous heuristics by preferring to set
        aside an Action card if possible and otherwise opting out.
        """

        if not choices:
            return None

        action_choices = [card for card in choices if card.is_action]
        if not action_choices:
            return None

        selection = self.choose_action(state, action_choices + [None])
        if selection in action_choices:
            return selection

        return None

    def should_reveal_trader(self, state: GameState, player: PlayerState, gained_card: Card, *, to_deck: bool) -> bool:
        """Decide whether to reveal Trader to exchange a gain for Silver."""

        return False

    def should_discard_exiled_copies(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to discard all Exiled copies of a just-gained card.

        Default: yes for anything worth having back (Stockpile, Horse-less
        engine pieces, treasures), no for junk that was deliberately Exiled
        to get it out of the deck (Bounty Hunter / Sanctuary fodder).
        """

        junk = {"Copper", "Curse", "Estate", "Hovel", "Necropolis", "Overgrown Estate"}
        return gained_card.name not in junk

    def should_play_weaver_on_discard(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Decide whether to play Weaver when it is discarded outside Clean-up."""

        return True

    def should_discard_for_vault(self, state: GameState, player: PlayerState) -> bool:
        """Decide if the player should discard two cards for Vault's reaction."""

        low_value = [
            card
            for card in player.hand
            if card.name == "Copper"
            or card.name == "Curse"
            or (card.is_victory and not card.is_action and card.cost.coins <= 2)
        ]
        return len(low_value) >= 2

    def choose_watchtower_reaction(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> Optional[str]:
        """Return 'trash', 'topdeck', or ``None`` when revealing Watchtower."""

        if gained_card.name == "Curse":
            return "trash"
        return None

    def should_topdeck_with_royal_seal(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to topdeck a gain thanks to Royal Seal."""

        return False

    def choose_coppers_for_counting_house(
        self, state: GameState, player: PlayerState, coppers: list[Card]
    ) -> list[Card]:
        """Choose which Coppers from the discard pile to reveal and take into
        hand when playing Counting House. Default: take all."""

        return list(coppers)

    def should_topdeck_with_way_of_seal(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to topdeck a gain thanks to Way of the Seal.

        Defaults to True: the player chose to play this Way specifically to
        topdeck gains, so the safe default is to take the topdeck.
        """

        return True


    def should_discard_deck_with_messenger(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to discard the deck when playing Messenger."""
        return False

    def should_topdeck_with_insignia(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to topdeck a card gained while Insignia is active."""
        return False

    def order_cards_for_topdeck(
        self, state: GameState, player: PlayerState, cards: list[Card]
    ) -> list[Card]:
        """Return cards in the order they should be placed back on the deck."""

        return list(cards)

    def should_react_with_market_square(
        self, state: GameState, player: PlayerState, trashed_card: Card
    ) -> bool:
        """Decide whether to discard Market Square to gain a Gold."""

        return True

    def choose_hunting_grounds_reward(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Choose between gaining a Duchy or three Estates when Hunting Grounds is trashed."""

        if state.supply.get("Duchy", 0) > 0:
            return "duchy"
        return "estates"

    def choose_way(self, state: GameState, card: Card, ways: list) -> Optional[object]:
        """Choose a Way to use when playing a card. Default is none."""
        return None

    def should_spend_favor_on_cave_dwellers(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to spend a Favor on Cave Dwellers' discard-then-draw.

        Default: spend whenever the hand contains a junk card (Curse, Copper,
        cheap Victory, Estate, or any non-Action Victory).
        """
        for card in player.hand:
            if card.name in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}:
                return True
            if card.is_victory and not card.is_action and card.cost.coins <= 2:
                return True
        return False

    def choose_card_to_discard_for_cave_dwellers(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card to discard when activating Cave Dwellers."""
        if not choices:
            return None
        picked = self.choose_cards_to_discard(state, player, choices, 1, reason="cave_dwellers")
        return picked[0] if picked else None

    def choose_card_to_topdeck_from_hand(
        self, state: GameState, player: PlayerState, choices: list[Card], reason: Optional[str] = None
    ) -> Optional[Card]:
        """Choose which card from hand to put on top of deck (Pilgrim, etc.).

        Default: prefer to top-deck the most valuable Action so it's drawn
        next turn, otherwise the cheapest junk.
        """
        if not choices:
            return None

        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.is_duration, c.name))

        treasures = [c for c in choices if c.is_treasure]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))

        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_action_to_trash_from_supply(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Lurker mode 1: pick an Action card in supply to trash.

        Default heuristic: prioritise cards that drain meaningful piles —
        the top of a split pile (Settlers exposes Bustling Village; Student
        drains the Wizards pile toward Lich). Ties broken by lowest cost so
        we don't spend value trashing premium cards.
        """
        if not choices:
            return None

        for name in ("Student", "Conjurer", "Sorcerer", "Settlers"):
            for c in choices:
                if c.name == name:
                    return c
        # Otherwise prefer the cheapest Action so we don't waste a high-value pile.
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_action_to_gain_from_trash(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Lurker mode 2: pick an Action in the trash to gain."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_lurker_mode(
        self, state: GameState, player: PlayerState, can_trash: bool, can_gain: bool
    ) -> str:
        """Return 'trash' or 'gain' for Lurker. Default: gain if any Action sits in trash, else trash."""
        if can_gain:
            return "gain"
        return "trash"

    def choose_continue_target(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick which $0-$4 card to gain and play via the Continue event."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.stats.actions, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_gain_from_trash(
        self, state: GameState, player: PlayerState, choices: list[Card], max_cost: int
    ) -> Optional[Card]:
        """Used by Lich's "+ gain a cheaper Action from trash" clause."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def use_amphora_now(self, state: GameState) -> bool:
        """Decide whether to take Amphora's bonus immediately."""
        return True

    def choose_torturer_attack(self, state: GameState, player: PlayerState) -> bool:
        """True discards; False takes a Curse (even from an empty pile)."""
        return tactical_defaults.torturer_should_discard(state, player)

    # ------------------------------------------------------------------
    # Intrigue decision hooks
    # ------------------------------------------------------------------

    def choose_card_to_topdeck_for_courtyard(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card from hand to put on top of deck after Courtyard's draw.

        Default: top-deck the most valuable Action so it's drawn next
        turn, otherwise the cheapest junk. Mirrors the Pilgrim heuristic.
        """
        hook = getattr(getattr(self, "strategy", None), "choose_card_to_topdeck_for_courtyard", None)
        if hook:
            return hook(state, player, choices)
        return self.choose_card_to_topdeck_from_hand(
            state, player, choices, reason="courtyard"
        )

    def choose_card_to_pass_for_masquerade(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card from hand to pass left during Masquerade.

        Default: pass the worst available junk (Curse, then cheap Victory,
        then Copper); otherwise the cheapest non-Action.
        """
        if not choices:
            return None

        priorities = ["Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c

        # Avoid passing useful Actions/Treasures: pick the cheapest non-Action card.
        non_actions = [c for c in choices if not c.is_action]
        if non_actions:
            return min(non_actions, key=lambda c: (c.cost.coins, c.name))
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def should_discard_estate_for_baron(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to discard an Estate for +$4 with Baron.

        Default: yes if any Estate is in hand.
        """
        return any(card.name == "Estate" for card in player.hand)

    def should_trash_mining_village(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to trash Mining Village for +$2.

        Mining Village is normally more valuable as a Village body, so
        the default keeps it. Trash only when the +$2 unlocks a key
        gain this turn (Province / Colony / Duchy in late game, or
        Gold) and we have enough actions to keep the chain going
        without this Village.
        """
        # If we'd waste actions by keeping it, lean toward trashing.
        plenty_of_actions = player.actions >= 1 and not any(
            c.is_action for c in player.hand
        )
        coins = player.coins + 2

        # Rough late-game/closing-buy heuristic.
        province_cost = 8
        if player.coins < province_cost <= coins and state.supply.get("Province", 0) > 0:
            return True
        colony_cost = 11
        if player.coins < colony_cost <= coins and state.supply.get("Colony", 0) > 0:
            return True

        # If Village body is dead weight (no remaining actions in hand
        # and we already have spare actions), the +$2 is pure upside.
        if plenty_of_actions and player.coins < 6 <= coins:
            return True

        return False

    def should_reveal_diplomat(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to reveal Diplomat as a Reaction to an Attack.

        Default: reveal whenever it's legal (hand size >= 5). The reaction
        actually trades 3 cards out for 2 drawn, which on net is small,
        but it does cycle and protect the hand position.
        """
        return len(player.hand) >= 5

    def choose_card_to_place_for_secret_passage(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card from hand to insert anywhere in the deck.

        Secret Passage's placement is mandatory: with a non-empty hand, a
        card must be moved into the deck. We therefore always return a
        choice when one is available.

        Default priority:
            1. Top-deck the best Action so it's drawn next.
            2. Otherwise top-deck the most valuable non-Copper Treasure.
            3. Otherwise (only junk in hand) bury the worst junk card,
               which the position hook places at the bottom of the deck.
        """
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        treasures = [c for c in choices if c.is_treasure and c.name != "Copper"]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))
        # Hand is only Coppers / Curses / cheap Victories. The placement
        # is still mandatory, so pick the worst junk to bury at the
        # bottom (handled by ``choose_secret_passage_position``).
        junk_priority = {"Curse": 0, "Copper": 1}

        def junk_rank(card: Card) -> tuple:
            base = junk_priority.get(card.name, 2)
            return (base, card.cost.coins, card.name)

        return min(choices, key=junk_rank)

    def choose_secret_passage_position(
        self,
        state: GameState,
        player: PlayerState,
        card: Card,
        deck_size: int,
    ) -> int:
        """Return an index 0..deck_size to insert the chosen card in the deck.

        ``deck_size`` is the size of the deck before insertion. Index 0
        means the bottom; ``deck_size`` means the top (drawn first).

        Default: top-deck Actions and good Treasures so they're drawn
        next; bury junk (Curses, Coppers, cheap Victories) at the
        bottom so it doesn't clog the next reshuffle's top.
        """
        is_junk = (
            card.name in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}
            or (card.is_victory and not card.is_action and card.cost.coins <= 2)
        )
        if is_junk:
            return 0
        return deck_size

    def choose_courtier_options(
        self, state: GameState, player: PlayerState, options: list[str], num_choices: int
    ) -> list[str]:
        """Pick ``num_choices`` distinct Courtier options.

        Options are 'action', 'buy', 'coins', 'gold'. Default priority:
        coins > gold > action > buy.
        """
        priority = ["coins", "gold", "action", "buy"]
        ordered = [opt for opt in priority if opt in options]
        return ordered[:num_choices]

    def choose_courtier_reveal(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose which card to reveal for Courtier (more types -> more bonuses)."""
        from .tactical_defaults import courtier_reveal
        return courtier_reveal(state, player, choices)

    def choose_minion_mode(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Choose Minion mode: 'coins' or 'discard'.

        Default: discard-and-redraw if the hand is ugly (>=3 junk cards),
        otherwise take the +$2.
        """
        junk_count = sum(
            1 for c in player.hand
            if c.name in {"Curse", "Copper", "Estate"}
            or (c.is_victory and not c.is_action and c.cost.coins <= 2)
        )
        if junk_count >= 3 or len(player.hand) <= 2:
            return "discard"
        return "coins"

    def choose_steward_mode(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Choose Steward's mode: 'trash', 'coins', or 'cards'.

        Default: trash while the hand still holds junk worth removing
        (Curse / Copper / cheap non-Action Victory); once the deck is
        thinned and no junk is drawn, take +$2 when short on money,
        otherwise +2 Cards. Strategies may override this to control the
        early-trash → later-payload arc.
        """
        has_junk = any(
            c.name in {"Curse", "Copper"}
            or (c.is_victory and not c.is_action and c.cost.coins <= 2)
            for c in player.hand
        )
        if has_junk:
            return "trash"
        if player.coins < 4:
            return "coins"
        return "cards"

    def choose_card_to_gain_for_replace(
        self, state: GameState, player: PlayerState, max_cost: int
    ) -> Optional[Card]:
        """Pick a card to gain via Replace, given its max cost."""
        from ..cards.registry import get_card

        candidates: list[Card] = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins > max_cost:
                continue
            if card.cost.potions > 0 or card.cost.debt > 0:
                continue
            if card.name == "Curse":
                continue
            candidates.append(card)

        if not candidates:
            return None
        return max(candidates, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def choose_card_to_gain_for_upgrade(
        self, state: GameState, player: PlayerState, exact_cost: int
    ) -> Optional[Card]:
        """Pick a card to gain via Upgrade (exact cost match)."""
        from ..cards.registry import get_card

        candidates: list[Card] = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins != exact_cost:
                continue
            if card.cost.potions > 0 or card.cost.debt > 0:
                continue
            if card.name == "Curse":
                continue
            candidates.append(card)

        if not candidates:
            return None
        # Prefer Action > Treasure > Victory; tie-break by named order.
        return max(
            candidates,
            key=lambda c: (c.is_action, c.is_treasure, c.is_victory, c.name),
        )

    def order_cards_for_scout(
        self, state: GameState, player: PlayerState, cards: list[Card]
    ) -> list[Card]:
        """Order non-Victory cards drawn by Scout for putting back on deck.

        Default: most valuable on top (drawn first).
        """
        return sorted(
            cards,
            key=lambda c: (c.is_action, c.is_treasure, c.cost.coins, c.name),
            reverse=True,
        )

    def choose_card_to_gain_for_saboteur(
        self, state: GameState, target: PlayerState, max_cost: int
    ) -> Optional[Card]:
        """Pick a card to gain after Saboteur trashed a card. ``target`` is the
        player choosing the gain. Default: highest-cost Action available."""
        from ..cards.registry import get_card

        candidates: list[Card] = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins > max_cost:
                continue
            if card.cost.potions > 0 or card.cost.debt > 0:
                continue
            if card.name == "Curse":
                continue
            candidates.append(card)

        if not candidates:
            return None
        return max(candidates, key=lambda c: (c.is_action, c.cost.coins, c.name))

    def should_discard_secret_chamber(
        self, state: GameState, player: PlayerState, reveal_count: int = 0
    ) -> bool:
        """Decide whether to reveal Secret Chamber as a Reaction to an Attack.

        ``reveal_count`` is how many times Secret Chamber has already
        been revealed against the current Attack trigger; the rules
        permit additional reveals but the engine asks again before
        each one.

        Default: reveal once per Attack — drawing 2 then putting 2 back
        cycles cards and bypasses the attack's hand-disruption. After
        the first reveal the net effect is zero hand-size change, so
        further reveals only waste shuffles and are skipped by default.
        """
        return reveal_count == 0

    def choose_secret_chamber_discards(
        self, state: GameState, player: PlayerState
    ) -> list[Card]:
        """Pick which cards to discard for Secret Chamber's main effect.

        Default: discard junk (Curses, cheap Victory, Estates, Coppers).
        """
        return [
            c for c in player.hand
            if c.name in {"Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"}
            or (c.is_victory and not c.is_action and c.cost.coins <= 2)
        ]

    def choose_secret_chamber_topdeck(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Pick 2 cards to put on top of deck after Secret Chamber's reaction.

        Default: keep the best 2 Actions/Treasures on top.
        """
        if not choices:
            return []
        ordered = sorted(
            choices,
            key=lambda c: (c.is_action, c.is_treasure, c.cost.coins, c.name),
            reverse=True,
        )
        return ordered[: min(2, len(choices))]

    def name_card_for_wishing_well(
        self, state: GameState, player: PlayerState
    ) -> Optional[str]:
        """Name a card to "wish for" with Wishing Well.

        The default heuristic guesses the most common card across the
        deck (top portion the player would hit) and discard. We weight
        the deck more than the discard since the next card comes off
        the deck. If the deck is empty but discard isn't, we use the
        discard, since that pile becomes the next deck after shuffle.
        """
        from collections import Counter

        deck_counts: Counter[str] = Counter(card.name for card in player.deck)
        discard_counts: Counter[str] = Counter(card.name for card in player.discard)

        # If deck is empty, the discard is about to become the deck.
        if not deck_counts and discard_counts:
            most_common = discard_counts.most_common(1)
            return most_common[0][0] if most_common else None

        if not deck_counts:
            return None

        # Combine, weighting deck heavily. Tie-break by name for determinism.
        scored: dict[str, int] = {}
        for name, count in deck_counts.items():
            scored[name] = scored.get(name, 0) + count * 10
        for name, count in discard_counts.items():
            scored[name] = scored.get(name, 0) + count

        if not scored:
            return None
        return max(scored.items(), key=lambda kv: (kv[1], kv[0]))[0]

    def order_cards_for_patrol(self, state: GameState, player: PlayerState, cards: list[Card]) -> list[Card]:
        """Return cards in draw priority order for Patrol's topdeck effect."""

        def priority(card: Card) -> tuple[int, int, str]:
            score = 0
            if card.is_action:
                score += 200
            if card.is_treasure:
                score += 100 + card.cost.coins
            score += card.cost.coins
            return (score, card.stats.cards, card.name)

        return sorted(cards, key=priority, reverse=True)

    def choose_treasures_to_set_aside_for_crypt(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> list[Card]:
        """Select treasures to set aside when playing Crypt.

        The default behaviour is conservative: leave all Treasures in play.
        """

        return []

    def choose_treasure_to_return_from_crypt(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> Optional[Card]:
        """Choose which set-aside treasure to return to hand for Crypt.

        By default this returns the most valuable treasure available.
        """

        if not treasures:
            return None

        return max(treasures, key=lambda card: (card.cost.coins, card.name))

    def choose_treasures_to_set_aside_with_trickster(
        self,
        state: GameState,
        player: PlayerState,
        treasures: list[Card],
        max_count: int,
    ) -> list[Card]:
        """Select up to ``max_count`` treasures to keep with Trickster."""

        if max_count <= 0 or not treasures:
            return []

        ordered = sorted(treasures, key=lambda card: (card.cost.coins, card.name), reverse=True)
        return ordered[:max_count]

    def choose_tragic_hero_treasure(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> Optional[Card]:
        """Select which treasure to gain from Tragic Hero's trash effect.

        Defaults to taking the most expensive treasure available.
        """

        if not treasures:
            return None

        return max(treasures, key=lambda card: (card.cost.coins, card.name))

    def choose_card_to_topdeck_from_discard(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose a card from discard to put on top of deck (Harbinger)."""
        if not choices:
            return None
        return max(choices, key=lambda card: (card.cost.coins, card.name))

    def choose_graverobber_mode(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Choose Graverobber mode: 'gain_from_trash' or 'upgrade'."""
        if "gain_from_trash" in options:
            return "gain_from_trash"
        return options[0] if options else "upgrade"

    def should_joust_province(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to set aside Province for Joust."""
        return True

    def should_reveal_tournament_province(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to reveal a Province from hand for Tournament.

        Default True: revealing is strictly favourable for the active player
        (Prize or Duchy on top of the deck) and denies opponents the +1
        Card / +$1 consolation when revealed defensively.
        """
        return True

    def choose_tournament_prize(
        self,
        state: GameState,
        player: PlayerState,
        choices: list[Card],
    ) -> Optional[Card]:
        """Pick a Prize (or Duchy) to gain from Tournament's reveal effect.

        Default: prefer any available Prize (Bag of Gold, Followers, Princess,
        Trusty Steed, Diadem) over a Duchy.
        """
        if not choices:
            return None
        # Static priority that's broadly reasonable.
        priority = {
            "Followers": 5,
            "Trusty Steed": 4,
            "Princess": 3,
            "Bag of Gold": 2,
            "Diadem": 1,
            "Duchy": 0,
        }
        return max(choices, key=lambda c: (priority.get(c.name, 0), c.name))

    def should_reveal_bane(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to reveal a Bane card to block a Young Witch attack.

        Default True — blocking a Curse is almost always worth a single hand
        reveal.
        """
        return True

    def choose_trusty_steed_options(
        self,
        state: GameState,
        player: PlayerState,
        options: list[str],
    ) -> list[str]:
        """Choose two of Trusty Steed's four options.

        Default: +2 Cards and +2 Actions (a generic Lab + Village). AIs may
        override to chase Silvers (deck-cycling combo) or coins.
        """
        return ["cards", "actions"]

    def should_set_aside_cargo_ship(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to set aside a gained card with Cargo Ship."""
        return gained_card.cost.coins >= 3

    def should_topdeck_treasury(self, state: GameState, player: PlayerState) -> bool:
        """Decide whether to topdeck Treasury at end of buy phase."""
        return True

    # --- Alchemy hooks -------------------------------------------------

    def should_topdeck_alchemist(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Whether to topdeck Alchemist at end of buy phase (when a Potion
        is in play). Default: yes — keeps the engine going."""
        return True

    def order_cards_for_apothecary_topdeck(
        self, state: GameState, player: PlayerState, cards: list[Card]
    ) -> list[Card]:
        """Choose the order to put cards back on top of the deck after
        Apothecary's reveal. Default: best card on top (drawn next)."""
        return sorted(
            cards,
            key=lambda c: (c.cost.coins, c.stats.cards, c.is_action, c.name),
        )

    def choose_golem_play_order(
        self, state: GameState, player: PlayerState, cards: list[Card]
    ) -> list[Card]:
        """Choose the order in which Golem plays the two revealed Actions.
        Default: cheapest first (more reliable +Actions before bigger payoff).
        """
        return sorted(cards, key=lambda c: (c.cost.coins, c.name))

    def choose_treasure_to_topdeck_with_herbalist(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose a Treasure from play to topdeck via Herbalist's discard
        trigger. Default: most valuable Treasure (skip Coppers if better
        options exist)."""
        if not choices:
            return None
        non_copper = [c for c in choices if c.name != "Copper"]
        pool = non_copper or choices
        return max(pool, key=lambda c: (c.cost.coins, c.stats.coins, c.name))

    # --- Seaside hooks -------------------------------------------------

    def choose_card_to_set_aside_for_haven(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Store a stranded Action or spare money; otherwise discard least value.

        Haven is mandatory, so the existing discard hook supplies its fallback.
        """
        picks = tactical_defaults.choose_next_turn_cards(state, player, choices, 1)
        if picks:
            return picks[0]
        picks = self.choose_cards_to_discard(state, player, choices, 1, reason="haven")
        return picks[0] if picks else None

    def choose_card_to_ambassador(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card to "reveal" with Ambassador (and return copies of)."""
        if not choices:
            return None

        # Prefer to recycle the worst card we have copies of.
        priorities = ["Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return None

    def choose_ambassador_return_count(
        self,
        state: GameState,
        player: PlayerState,
        revealed: Card,
        maximum: int,
    ) -> int:
        """How many copies of the revealed card to return to the Supply.

        Ambassador returns "up to 2" copies, and returning zero is legal --
        that is how the attack is used purely to hand an opponent a card.
        Default: shed every copy of junk, keep all but one of anything else.
        """

        junk = {"Curse", "Estate", "Copper", "Hovel", "Overgrown Estate"}
        return maximum if revealed.name in junk else min(1, maximum)

    def choose_pile_to_embargo(
        self, state: GameState, player: PlayerState
    ) -> Optional[str]:
        """Choose which Supply pile to place an Embargo token on.

        Default: embargo Province if available; otherwise the most expensive
        Action / Victory in the Supply.
        """
        from ..cards.registry import get_card

        if state.supply.get("Province", 0) > 0:
            return "Province"

        candidates = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            if name in {"Curse", "Copper"}:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            candidates.append((card.cost.coins, name))

        if not candidates:
            return None
        candidates.sort(reverse=True)
        return candidates[0][1]

    def choose_smugglers_target(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick the most valuable card to smuggle (default: highest cost)."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def choose_card_to_set_aside_for_island(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card from hand to send to the Island mat with Island."""
        if not choices:
            return None

        # Prefer to exile junk (Curse > non-Action Victory > Copper).
        priorities = ["Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c

        # Otherwise put away a non-action victory card if any.
        greens = [c for c in choices if c.is_victory and not c.is_action]
        if greens:
            return min(greens, key=lambda c: (c.cost.coins, c.name))

        return None

    def choose_pirate_ship_mode(
        self, state: GameState, player: PlayerState, tokens: int
    ) -> str:
        """Decide between attacking and cashing in Pirate Ship tokens."""
        if tokens >= 3:
            return "coins"
        return "attack"

    def choose_treasure_to_trash_with_pirate_ship(
        self,
        state: GameState,
        player: PlayerState,
        target: PlayerState,
        treasures: list[Card],
    ) -> Optional[Card]:
        """Pick which revealed Treasure to trash from the target."""
        if not treasures:
            return None
        return max(treasures, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_gain_with_blockade(
        self, state: GameState, player: PlayerState, max_cost: int
    ) -> Optional[Card]:
        """Pick a Supply card costing up to ``max_cost`` to gain with Blockade."""
        from ..cards.registry import get_card

        candidates = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins > max_cost:
                continue
            if card.cost.potions > 0 or card.cost.debt > 0:
                continue
            if card.name == "Curse":
                continue
            candidates.append(card)

        if not candidates:
            return None
        return max(candidates, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def should_play_gain_with_sailor(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Decide whether to play a freshly gained Duration card via Sailor.

        Sailor only triggers on Duration gains; this hook just lets a player
        opt out (e.g. if they don't want to dirty in-play with the card).
        Default: always play it, matching the printed-card mandate.
        """
        return True

    def choose_sailor_trash(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick a card to optionally trash at the start of Sailor's next turn."""
        priorities = ["Curse", "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return None

    # ------------------------------------------------------------------
    # Rising Sun decision hooks
    # ------------------------------------------------------------------

    def should_take_gold_mine_gold(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether Gold Mine should gain a Gold (taking 4 Debt).

        Default: take the Gold whenever the player can pay off the Debt
        within a turn or two — i.e. the deck regularly produces $4+ — but
        skip when already burdened by Debt.
        """
        if state.supply.get("Gold", 0) <= 0:
            return False
        if player.debt > 0:
            return False
        return True

    def choose_kitsune_options(
        self,
        state: GameState,
        player: PlayerState,
        options: list[str],
    ) -> list[str]:
        """Pick two of Kitsune's four options.

        Default heuristic: prefer cursing opponents, then +$2, then +2
        Actions, falling back to gaining a Silver.
        """
        priority = ["curse", "coins", "action", "silver"]
        ordered = [opt for opt in priority if opt in options]
        return ordered[:2]

    def should_rustic_village_discard(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether Rustic Village should discard 2 for +1 Card.

        Default: discard when there are at least two clearly low-value cards
        in hand (Curse, Copper, cheap Victory).
        """
        low_value = 0
        for card in player.hand:
            if card.name in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}:
                low_value += 1
            elif card.is_victory and not card.is_action and card.cost.coins <= 2:
                low_value += 1
        return low_value >= 2

    def should_reveal_snake_witch(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Decide whether to reveal Snake Witch's hand to curse opponents.

        Default: reveal whenever doing so would actually curse someone (the
        Curse pile isn't empty) — handing back Snake Witch to its pile is a
        small loss in exchange for distributing Curses.
        """
        if state.supply.get("Curse", 0) <= 0:
            return False
        return any(other is not player for other in state.players)

    def choose_asceticism_overpay(
        self, state: GameState, player: PlayerState, available: int
    ) -> int:
        """Choose how much extra coin to pay on top of Asceticism's $2.

        Default: trash low-value cards (Curse, Copper, cheap Victory) only,
        capped by available coins and hand size.
        """
        cheap = [
            card
            for card in player.hand
            if card.name in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}
            or (card.is_victory and not card.is_action and card.cost.coins <= 2)
        ]
        return min(len(cheap), available)

    def choose_sickness_mode(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Pick Sickness's mode at end of turn: 'curse' or 'discard'.

        Default: discard 3 if the hand contains 3+ junk cards (Curses,
        Coppers, cheap Victory cards), otherwise take the Curse onto your
        deck.
        """
        junk = sum(
            1
            for card in player.hand
            if card.name in {"Curse", "Copper", "Estate"}
            or (card.is_victory and not card.is_action and card.cost.coins <= 2)
        )
        if junk >= 3:
            return "discard"
        return "curse"

    def choose_riverboat_set_aside(
        self, state: GameState, player: PlayerState, candidates: list[Card]
    ) -> Card | None:
        """Pick which $5 non-Duration Action card Riverboat sets aside.

        Default: prefer cards that produce extra cards/actions and survive
        being played repeatedly across turns. Falls back to the first
        candidate.
        """
        if not candidates:
            return None
        return max(
            candidates,
            key=lambda c: (
                c.stats.cards * 2 + c.stats.actions + c.stats.coins,
                c.name,
            ),
        )

    # ------------------------------------------------------------------
    # Prosperity 2E hooks
    # ------------------------------------------------------------------

    def choose_mastermind_action(self, state, player, choices):
        return self.choose_action(state, choices + [None])

    def choose_coffers_for_debt(self, state, player, maximum):
        """Choose 0..maximum Coffers to spend on debt; default pays it down."""
        return maximum

    def choose_mine_treasure(self, state, player, choices):
        """Choose the optional Mine trash separately from playing Treasures."""
        return self.choose_treasure(state, choices)

    def choose_mine_gain(self, state, player, choices):
        return self.choose_buy(state, choices)

    def choose_kind_emperor_gain(self, state, player, choices):
        return self.choose_buy(state, choices + [None])

    def choose_anvil_treasure_to_discard(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Anvil: pick a Treasure to discard from hand to gain a card up to $4.

        Default: discard the cheapest Treasure (Copper preferred) to fuel a
        better gain.
        """
        if not choices:
            return None
        coppers = [c for c in choices if c.name == "Copper"]
        if coppers:
            return coppers[0]
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_anvil_gain(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Anvil: pick which $0-$4 card to gain after discarding a Treasure."""
        return self.choose_free_gain(state, player, choices,
            FreeGainContext.build(state, player, "Anvil", mandatory=False))

    def choose_cards_to_set_aside_for_grotto(
        self, state: GameState, player: PlayerState, hand: list[Card]
    ) -> list[Card]:
        """Grotto: pick up to 4 cards from hand to set aside; next turn they
        are discarded and replaced by fresh draws.

        Default: only dead cards (Curses and pure Victory cards), which cost
        nothing to give up this turn and become live draws next turn.
        """
        dead = [
            c
            for c in hand
            if c.name == "Curse"
            or (c.is_victory and not c.is_action and not c.is_treasure)
        ]
        return dead[:4]

    def choose_card_to_gain_from_trash_with_shaman(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Shaman setup rule: pick which trashed card (cost <= $6) to gain.

        The gain is mandatory; returning None lets the engine pick the least
        harmful option. Default: the most expensive non-junk card.
        """
        if not choices:
            return None
        return max(
            choices,
            key=lambda c: (
                c.name != "Curse",
                not (c.is_victory and not c.is_action and c.cost.coins <= 2),
                c.cost.coins,
                c.name,
            ),
        )

    def should_trash_fools_gold_for_gold(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Fool's Gold reaction: another player gained a Province; trash a
        Fool's Gold from hand to gain a Gold onto your deck?

        Default heuristic: react when holding several Fool's Golds (the
        remaining ones keep their +$4 bonus) or when the deck is short of
        Gold; otherwise keep it as money.
        """
        # With Shaman's setup rule the reaction can be free: the trashed
        # Fool's Gold costs $2, so its owner takes it straight back at the
        # start of their next turn. That only holds when this player acts
        # next (an intervening player would claim it first) and for ONE copy
        # per trigger: Shaman returns a single card per turn, so a second
        # trashed copy (or one already in the trash) would go to the next
        # player instead, together with its Rich Silver.
        if state.game_uses_shaman():
            if any(c.name == "Fool's Gold" for c in state.trash):
                return False
            players = list(state.players)
            gainer = state.turn_player
            if gainer not in players or gainer is player:
                return False
            # A skipped turn (Lich) means this player does not act next.
            if getattr(player, "turns_to_skip", 0):
                return False
            # An extra turn already scheduled for the gainer (Outpost,
            # Mission, Voyage, Journey, Fleet) means they act again first
            # and would take the Fool's Gold themselves.
            for flag in (
                "outpost_pending",
                "mission_extra_turn_pending",
                "voyage_extra_turn_pending",
                "journey_extra_turn_pending",
            ):
                if getattr(gainer, flag, False):
                    return False
            if getattr(state, "fleet_extra_round_active", False):
                return False
            # Generic extra-turn flag (Seize the Day and friends).
            if getattr(state, "extra_turn", False):
                return False
            nxt = players[(players.index(gainer) + 1) % len(players)]
            if nxt is not player:
                return False
            # The start-of-turn gain takes ONE card, chosen by this AI. If
            # something already in the trash would be picked ahead of the
            # Fool's Gold (a Silver, say), the Fool's Gold would be left for
            # the opponent, so the reaction is not free.
            from ..cards.registry import get_card

            probe = get_card("Fool's Gold")
            candidates = [
                c
                for c in state.trash
                if c.cost.potions == 0
                and c.cost.debt == 0
                and state.get_card_cost(player, c) <= 6
            ] + [probe]
            pick = self.choose_card_to_gain_from_trash_with_shaman(
                state, player, candidates
            )
            return pick is probe
        count_in_hand = sum(1 for card in player.hand if card.name == "Fool's Gold")
        if count_in_hand > 1:
            return True
        existing_gold = sum(1 for card in player.all_cards() if card.name == "Gold")
        return existing_gold < 2

    def choose_wheelwright_discard(
        self, state: GameState, player: PlayerState, hand: list[Card]
    ) -> list[Card] | None:
        """Wheelwright: candidate cards to discard, in preference order.

        The card tries each candidate in turn and discards the first one for
        which the AI actually wants to gain an Action of that cost or less;
        return None (or an empty list) to never discard. Default: Curses,
        then pure Victory cards, then Coppers.
        """
        ranked = []
        for card in hand:
            if card.name == "Curse":
                ranked.append((0, card))
            elif card.is_victory and not card.is_action and not card.is_treasure:
                ranked.append((1, card))
            elif card.name == "Copper":
                ranked.append((2, card))
        ranked.sort(key=lambda item: (item[0], item[1].cost.coins, item[1].name))
        return [card for _, card in ranked]

    def choose_card_to_topdeck_for_clerk(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Clerk attack: opponent picks a card from hand to topdeck."""
        return self.choose_card_to_topdeck_from_hand(
            state, player, choices, reason="clerk"
        )

    def should_play_clerk_reaction(
        self, state: GameState, player: PlayerState, clerk: Card | None = None
    ) -> bool:
        """Clerk reaction: at start of turn, may play this from hand."""

        return True

    def choose_investment_mode(
        self, state: GameState, player: PlayerState, can_trash_this: bool
    ) -> str:
        """Investment: 'coin' (+$1) or 'trash' (trash Investment for +1 VP
        per differently named Treasure revealed).

        Default: trash if doing so reveals at least 2 distinct Treasure
        names, otherwise take the coin.
        """
        if not can_trash_this:
            return "coin"
        from dominion.strategy.card_policies import investment_points
        if investment_points(state, player) >= 2:
            return "trash"
        return "coin"

    def choose_treasure_to_trash_for_investment(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Legacy hook for the old Investment implementation.

        Official Investment no longer trashes a Treasure from hand; card code
        uses ``choose_card_to_trash`` for the mandatory hand trash instead.
        """
        if not choices:
            return None
        # Prefer trashing the cheapest Treasure that still has duplicates.
        coppers = [c for c in choices if c.name == "Copper"]
        if coppers:
            return coppers[0]
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def should_topdeck_with_tiara(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Tiara: when you gain a card, you may put it onto your deck.

        Default: topdeck Action and Treasure gains worth $4+, never topdeck
        junk like Curse or Copper.
        """
        if gained_card.name in {"Curse", "Copper", "Ruins"}:
            return False
        if gained_card.is_victory and not gained_card.is_action:
            # Victory cards go to the deck only if they're worth playing soon
            # (e.g. Province for end-game) — let the AI keep them in discard.
            return False
        return gained_card.cost.coins >= 4

    def should_replay_treasure_with_tiara(
        self, state: GameState, player: PlayerState, treasure: Card
    ) -> bool:
        """Tiara: once per turn, when you play a Treasure, you may play it again.

        Default: yes — replaying any treasure is strictly positive.
        """
        return True

    def choose_card_for_war_chest(
        self, state: GameState, opponent: PlayerState, supply_choices: list[Card]
    ) -> Card | None:
        """Player to the left of War Chest's owner names a card.

        Default heuristic: name a strong $5 card the opponent might want next
        (Witch, Mountebank, Wharf, Goons, etc.), falling back to the most
        expensive supply card.
        """
        if not supply_choices:
            return None
        priority = [
            "Witch",
            "Mountebank",
            "Goons",
            "Wharf",
            "Ghost Ship",
            "Bishop",
            "City",
            "Vault",
            "Watchtower",
            "Province",
            "Gold",
        ]
        for name in priority:
            for card in supply_choices:
                if card.name == name:
                    return card
        return max(supply_choices, key=lambda c: (c.cost.coins, c.name))

    def choose_war_chest_gain(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """War Chest: gain a $0-$5 card not previously named this turn."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def choose_crystal_ball_action(
        self, state: GameState, player: PlayerState, top_card: Card
    ) -> str:
        """Crystal Ball: 'trash', 'discard', 'play', or 'leave'.

        Default: trash junk (Curse, Copper, low Estate); play valuable
        Treasures/Actions; leave anything else.
        """
        if top_card.name in {"Curse", "Ruins"}:
            return "trash"
        if top_card.name == "Copper" and len([
            c for c in player.hand if c.name == "Copper"
        ]) >= 2:
            return "trash"
        if top_card.is_action and player.actions > 0:
            return "play"
        if top_card.is_treasure and top_card.name != "Copper":
            return "play"
        if top_card.is_victory and not top_card.is_action:
            return "discard"
        return "leave"

    def should_play_charlatan_curse_attack(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Hook for AIs that may want to skip Charlatan's Curse attack."""
        return True

    # ------------------------------------------------------------------
    # Guilds — Overpay decision hooks
    # ------------------------------------------------------------------

    def choose_overpay_amount(
        self,
        state: GameState,
        player: PlayerState,
        card: Card,
        max_amount: int,
    ) -> int:
        """How many coins to overpay when buying ``card``."""
        if max_amount <= 0:
            return 0

        name = getattr(card, "name", "")
        if name == "Masterpiece":
            return max_amount
        if name == "Stonemason":
            for target in (5, 4, 3):
                if max_amount >= target:
                    return target
            return 0
        if name == "Doctor":
            junk_in_deck = sum(
                1
                for c in player.deck + player.discard
                if c.name in {"Curse", "Copper", "Estate"}
            )
            if junk_in_deck >= 3:
                return min(max_amount, 2)
            if junk_in_deck >= 1:
                return min(max_amount, 1)
            return 0
        if name == "Herald":
            actions_in_discard = sum(1 for c in player.discard if c.is_action)
            return min(max_amount, actions_in_discard, 2)
        if name == "Infirmary":
            # Each $1 overpaid plays the Infirmary once (+1 Card, may trash a
            # card from hand). Pay for one play per junk card still in hand
            # plus one speculative draw, while junk remains to trash.
            junk = {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}
            junk_in_hand = sum(1 for c in player.hand if c.name in junk)
            junk_in_deck = sum(
                1 for c in player.deck + player.discard if c.name in junk
            )
            if junk_in_hand == 0 and junk_in_deck == 0:
                return 0
            return min(max_amount, junk_in_hand + 1, 3)
        return 0

    def choose_doctor_overpay_action(
        self,
        state: GameState,
        player: PlayerState,
        card: Card,
    ) -> str:
        """Pick what Doctor's overpay does to the peeked top-of-deck card."""
        if card.name in {"Curse", "Copper", "Estate", "Hovel", "Overgrown Estate"}:
            return "trash"
        if card.is_victory and not card.is_action and card.cost.coins <= 2:
            return "trash"
        if card.is_victory and not card.is_action:
            return "discard"
        return "topdeck"

    # ------------------------------------------------------------------
    # Adventures hooks
    # ------------------------------------------------------------------

    def should_call_from_tavern(
        self, state: GameState, player: PlayerState, card: Card, trigger: str, *args
    ) -> bool:
        """Decide whether to call ``card`` off the Tavern mat for a trigger.

        Each Reserve card override decides which trigger applies to it; this
        hook lets AIs opt out (e.g. save Coin of the Realm for a bigger turn).
        Default: always call when offered — Reserve effects are always at
        least neutral.
        """
        return True

    def should_exchange_traveller(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Decide whether to exchange a Traveller for the next in its chain."""
        return True

    def choose_traveller_exchange(
        self, state: GameState, player: PlayerState, card: Card
    ) -> bool:
        """Same as above; alias used by some pathways."""
        return self.should_exchange_traveller(state, player, card)

    def should_topdeck_with_travelling_fair(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Topdeck a gain through Travelling Fair? Default: yes for valuable
        cards (Action / Treasure costing $3+)."""
        if gained_card.name in {"Curse", "Copper", "Ruins"}:
            return False
        if gained_card.is_action or gained_card.is_treasure:
            return gained_card.cost.coins >= 3
        return False

    def choose_pile_for_token(
        self, state: GameState, player: PlayerState, token_kind: str
    ) -> str | None:
        """Pick an Action Supply pile to place the given token on."""
        from ..cards.registry import get_card

        candidates: list[tuple[int, str]] = []
        for name, count in state.supply.items():
            if count <= 0:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if not card.is_action:
                continue
            # Don't replace own existing token on the same pile.
            if state.has_pile_token(player, name, token_kind):
                continue
            score = player.count_in_deck(name) * 10 + card.cost.coins
            candidates.append((score, name))
        if not candidates:
            return None
        candidates.sort(reverse=True)
        return candidates[0][1]

    def choose_quest_mode(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str | None:
        """Pick which Quest cost to pay (attack / two_curses / six_cards)."""
        if "attack" in options:
            return "attack"
        if "two_curses" in options:
            return "two_curses"
        if "six_cards" in options:
            return "six_cards"
        return None

    def choose_card_to_save(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick a card from hand to set aside for the Save event.

        Default: prefer to save the most expensive Action so it survives
        the cleanup discard.
        """
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.name))
        treasures = [c for c in choices if c.is_treasure and c.name != "Copper"]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))
        # Fallback: save anything (better than nothing).
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_inherit(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick a non-Command Action costing up to $4 to set aside."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_card_to_raze(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick a card to trash with Raze."""
        if not choices:
            return None
        # Prefer trashing junk first for thinning.
        priorities = ["Curse", "Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_keep_from_raze(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Among the cards Raze peeked, choose one to add to hand."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        treasures = [c for c in choices if c.is_treasure and c.name != "Copper"]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_amulet_mode(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Pick Amulet's mode: 'coin', 'trash', or 'silver'."""
        # Priority: trash junk if available, else coin, else silver.
        if "trash" in options:
            for c in player.hand:
                if c.name in {"Curse", "Estate", "Copper"}:
                    return "trash"
        if "coin" in options:
            return "coin"
        if "silver" in options:
            return "silver"
        return options[0]

    def choose_gear_set_aside(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Optionally save up to two useful cards without sacrificing a buy."""
        return tactical_defaults.choose_next_turn_cards(state, player, choices, 2)

    def choose_gain_for_alms(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick a card to gain via Alms ($0-$4)."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_gain_for_ball(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick one of two Ball gains ($0-$4)."""
        return self.choose_gain_for_alms(state, player, choices)

    def choose_gain_for_bargain(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        return self.choose_gain_for_alms(state, player, choices)

    def choose_gain_for_seaway(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick which $0-$4 Action to gain (and place +1 Buy token on its pile)."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_gain_for_summon(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick which $0-$4 Action to gain via Summon (played at start of next turn)."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_treasures_to_play_for_storyteller(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Pick up to 3 Treasures to play with Storyteller."""
        ordered = sorted(choices, key=lambda c: (c.stats.coins, c.cost.coins), reverse=True)
        return ordered[:3]

    def choose_card_to_transmogrify(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Pick a card to trash for Transmogrify."""
        priorities = ["Curse", "Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        if not choices:
            return None
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_gain_for_transmogrify(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def choose_disciple_action_to_replay(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_treasure_for_hero(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_set_aside_for_ratcatcher(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        priorities = ["Curse", "Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return None

    def choose_teacher_token(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Teacher: pick which token to place when called."""
        for kind in ("+1 Card", "+1 Action", "+$1", "+1 Buy"):
            if kind in options:
                return kind
        return options[0] if options else "+1 Card"

    def choose_herald_overpay_topdeck(
        self,
        state: GameState,
        player: PlayerState,
        choices: list[Card],
    ) -> Optional[Card]:
        """Pick a card from discard to put on top of deck via Herald overpay."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        treasures = [c for c in choices if c.is_treasure and c.name != "Copper"]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))
        return None

    # ------------------------------------------------------------------
    # Dark Ages decision hooks
    # ------------------------------------------------------------------

    def should_trash_hovel_on_victory(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Hovel reaction: trash self when gaining a Victory card. Default: always."""
        return True

    def should_discard_survivors_reveal(
        self, state: GameState, player: PlayerState, revealed: list[Card]
    ) -> bool:
        """Survivors: discard the two revealed cards instead of topdecking?

        Default heuristic: discard if any revealed card is junk
        (Curse/Ruins/Estate/Copper); keep good cards on top.
        """
        for card in revealed:
            if card.name == "Curse" or card.is_ruins:
                return True
            if card.name == "Copper":
                return True
            if card.is_victory and not card.is_action and card.cost.coins <= 2:
                return True
        return False

    def choose_squire_option(
        self, state: GameState, player: PlayerState, options: list[str]
    ) -> str:
        """Squire: pick 'actions', 'buys', or 'silver'.

        Default: silver if available, else actions.
        """
        if "silver" in options and state.supply.get("Silver", 0) > 0:
            return "silver"
        if "actions" in options:
            return "actions"
        return options[0] if options else "actions"

    def choose_attack_to_gain_from_squire(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """When Squire is trashed, pick an Attack card to gain."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def should_trash_with_hermit(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Hermit: optionally trash a non-Treasure from discard or hand."""
        if not choices:
            return None
        priorities = ["Curse", "Ruins", "Abandoned Mine", "Ruined Library",
                      "Ruined Market", "Ruined Village", "Survivors",
                      "Estate", "Hovel", "Overgrown Estate"]
        for name in priorities:
            for card in choices:
                if card.name == name:
                    return card
        return None

    def choose_card_to_gain_with_hermit(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Hermit: pick a $0-$3 card to gain."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_storeroom_first_discards(
        self, state: GameState, player: PlayerState, hand: list[Card]
    ) -> list[Card]:
        """Storeroom: pick which cards to discard for +1 Card each."""
        ordered = sorted(hand, key=lambda c: (c.cost.coins, c.name))
        # Discard low-value cards
        return [c for c in ordered if c.name in {"Curse", "Estate", "Copper"} or c.is_ruins]

    def choose_storeroom_second_discards(
        self, state: GameState, player: PlayerState, hand: list[Card]
    ) -> list[Card]:
        """Storeroom: pick cards to discard for +$1 each."""
        return [c for c in hand if c.name in {"Curse", "Estate", "Copper"} or c.is_ruins]

    def choose_card_to_trash_for_forager(self, state, player, choices):
        """Forager: pick the mandatory trash from hand."""
        return self.choose_card_to_trash(state, choices)

    def choose_card_to_trash_for_graverobber(self, state, player, choices):
        """Graverobber: pick the Action to upgrade by up to $3."""
        return self.choose_card_to_trash(state, choices)

    def choose_card_to_gain_with_graverobber(self, state, player, choices, mode):
        """Graverobber: pick the gain; ``mode`` tells the trash from the Supply."""
        return self.choose_buy(state, choices + [None])

    def choose_card_to_trash_for_death_cart(self, state, player, cart, actions):
        """Death Cart: an Action from hand, the cart itself, or None for neither."""
        choice = self.should_trash_action_for_death_cart(state, player, actions)
        return cart if choice is None else choice

    def should_trash_action_for_death_cart(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Death Cart: pick an Action to trash for +$5, or None to skip."""
        if not choices:
            return None
        # Prefer to trash a Ruins or Cultist; otherwise the cheapest Action
        for c in choices:
            if c.is_ruins or c.name == "Cultist":
                return c
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_band_of_misfits_target(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Select a mandatory target from the card's current legal menu."""
        return tactical_defaults.choose_supply_action_target(state, player, choices)

    def should_catacombs_discard_three(
        self, state: GameState, player: PlayerState, revealed: list[Card]
    ) -> bool:
        """Catacombs: discard the 3 revealed and draw 3 fresh, or take to hand?

        Default: take to hand if any revealed card is good (action/treasure
        $3+); otherwise discard and draw fresh.
        """
        keep_score = sum(
            1 for c in revealed
            if c.is_action or (c.is_treasure and c.cost.coins >= 3)
        )
        return keep_score < 2

    def choose_card_to_gain_with_catacombs(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Catacombs: when trashed, pick a cheaper card to gain."""
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def should_replay_treasure_with_counterfeit(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Counterfeit: pick a Treasure to play twice and trash, or None."""
        hook = getattr(getattr(self, "strategy", None), "should_replay_treasure_with_counterfeit", None)
        if hook:
            return hook(state, player, choices)
        return tactical_defaults.counterfeit_treasure(state, player, choices)

    def should_play_cultist_chain(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Cultist: chain another Cultist from hand if possible."""
        return True

    def choose_swindler_replacement(self, state, player, target, choices):
        """Choose a weak replacement for the opponent, independently of buying."""
        return min(choices, key=lambda c: (
            0 if c.name == "Curse" else 1 if c.is_victory else 2,
            c.stats.cards + c.stats.actions + c.stats.coins, c.name,
        )) if choices else None

    def name_card_for_mystic(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Mystic: name a card likely to be the top of the deck.

        Default: most common non-Copper card in deck+discard, else 'Copper'.
        """
        from collections import Counter
        counts = Counter(
            c.name for c in (player.deck + player.discard)
            if c.name != "Copper"
        )
        if counts:
            return counts.most_common(1)[0][0]
        return "Copper"

    def choose_card_to_discard_for_pillage(
        self, state: GameState, attacker: PlayerState, target: PlayerState,
        hand: list[Card],
    ) -> Card | None:
        """Pillage: attacker chooses a card from target's hand to discard.

        A plain Victory card does nothing in hand, so hit a useful card first.
        """
        if not hand:
            return None
        return max(hand, key=lambda c: (
            state.is_action(c) or state.is_treasure(c), c.cost.coins, c.is_action, c.name
        ))

    def should_gain_from_trash_with_rogue(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Rogue: choose its mandatory gain when an eligible trash card exists."""
        from .tactical_defaults import rogue_gain
        return rogue_gain(state, player, choices)

    def choose_card_to_trash_for_altar(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Altar: trash a card from hand."""
        if not choices:
            return None
        priorities = ["Curse", "Ruins", "Abandoned Mine", "Ruined Library",
                      "Ruined Market", "Ruined Village", "Survivors",
                      "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_gain_with_altar(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Altar: gain a card costing up to $5."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def should_play_mercenary_trash(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Mercenary: optionally trash exactly 2 cards from hand."""
        priorities = ["Curse", "Ruins", "Abandoned Mine", "Ruined Library",
                      "Ruined Market", "Ruined Village", "Survivors",
                      "Estate", "Hovel", "Overgrown Estate", "Copper"]
        ordered: list[Card] = []
        for name in priorities:
            for c in choices:
                if c.name == name and c not in ordered:
                    ordered.append(c)
                    if len(ordered) == 2:
                        return ordered
        return ordered if len(ordered) == 2 else []

    def choose_card_to_trash_with_junk_dealer(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Junk Dealer: trash a card from hand."""
        if not choices:
            return None
        priorities = ["Curse", "Ruins", "Abandoned Mine", "Ruined Library",
                      "Ruined Market", "Ruined Village", "Survivors",
                      "Estate", "Hovel", "Overgrown Estate", "Copper"]
        for name in priorities:
            for c in choices:
                if c.name == name:
                    return c
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def should_scavenger_discard_deck(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Scavenger: discard your deck?"""
        return len(player.deck) >= 3

    def choose_card_to_topdeck_with_scavenger(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Scavenger: optionally pick a card from discard to topdeck."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        treasures = [c for c in choices if c.is_treasure and c.name != "Copper"]
        if treasures:
            return max(treasures, key=lambda c: (c.cost.coins, c.name))
        return None

    def choose_dame_anna_trash(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> list[Card]:
        """Dame Anna: trash up to 2 cards from hand."""
        priorities = ["Curse", "Ruins", "Abandoned Mine", "Ruined Library",
                      "Ruined Market", "Ruined Village", "Survivors",
                      "Estate", "Hovel", "Overgrown Estate", "Copper"]
        result: list[Card] = []
        for name in priorities:
            for c in choices:
                if c.name == name and c not in result:
                    result.append(c)
                    if len(result) == 2:
                        return result
        return result

    def choose_card_to_gain_with_dame_natalie(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Dame Natalie: optionally gain a $0-$3 card."""
        if not choices:
            return None
        actions = [c for c in choices if c.is_action]
        if actions:
            return max(actions, key=lambda c: (c.cost.coins, c.stats.cards, c.name))
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_trash_for_knight_attack(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Knight attack: the attacked player picks which revealed $3-$6 card to trash.

        Default: give up a revealed Knight first (that also trashes the
        attacking Knight), otherwise the cheapest card.
        """
        if not choices:
            return None
        return min(
            choices,
            key=lambda c: (not c.is_knight, c.cost.coins, c.is_action, c.name),
        )

    def choose_card_to_trash_for_rogue_attack(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Rogue attack: the attacked player picks which revealed $3-$6 card to trash.

        Unlike a Knight attack, trashing a Knight here does not take the
        attacker's card with it, so the default is simply the cheapest card.
        """
        if not choices:
            return None
        return min(choices, key=lambda c: (c.cost.coins, c.is_action, c.name))

    def choose_action_to_discard_for_figurine(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Choose Figurine's optional discard; return None to keep all Actions."""
        return min(choices, key=lambda c: (c.cost.coins, c.name), default=None)

    def choose_treasure_to_discard_for_stables(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Stables: discard a Treasure for +3 Cards +1 Action, or None to decline.

        Default: Copper, then Spoils (it is kept for a later turn instead of
        being returned to its pile), then Silver, then anything else.
        """
        if not choices:
            return None

        def priority(card: Card) -> tuple:
            if card.name == "Copper":
                return (0, card.name)
            if card.name == "Spoils":
                return (1, card.name)
            if card.name == "Silver":
                return (2, card.name)
            return (3, card.cost.coins, card.name)

        return min(choices, key=priority)

    def choose_treasure_to_trash_for_spice_merchant(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Spice Merchant: Treasure to trash, or None to decline (it is optional).

        Default: only ever trash a Copper.
        """
        for card in choices:
            if card.name == "Copper":
                return card
        return None

    def choose_spice_merchant_mode(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Spice Merchant mode after trashing: ``"cards"`` or ``"coins"``.

        Default: draw when there are Actions left to play or no Action left
        to spend, else take the money when the hand is short of $3.
        """
        if any(card.is_action for card in player.hand):
            return "cards"
        if player.actions <= 0:
            return "cards"
        return "cards" if player.coins < 3 else "coins"

    def choose_armory_gain(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Armory: choose a card costing up to $4 to gain onto the deck."""
        if not choices:
            return None
        chosen = self.choose_buy(state, list(choices) + [None])
        if chosen is not None and chosen in choices:
            return chosen
        return max(choices, key=lambda c: (c.cost.coins, c.stats.cards, c.name))

    def choose_artificer_discards(self, state, player, choices):
        """Return physical discards, or None to use the legacy gain budget."""
        return None

    def choose_artificer_gain_after_discard(self, state, player, choices, planned):
        """Optional gain from the fresh exact-cost menu after discarding.

        Keep a legal legacy plan. An invalidated plan can select another gain
        through purchase preferences; an unplanned gain is declined by default.
        """
        if planned is None:
            return None
        matching = next((c for c in choices if c.name == planned.name), None)
        return matching or self.choose_buy(state, list(choices) + [None])

    def choose_artificer_gain(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Artificer: card to gain onto the deck (its cost is the discard count).

        ``choices`` only contains cards whose cost the hand can pay for.
        Default: spend junk only — never discard more cards than the hand
        holds in Curses, non-Action Victory cards and Coppers — and skip
        free ($0) gains.
        """
        if not choices:
            return None
        from dominion.cards.adventures.artificer import is_artificer_junk

        junk = sum(1 for card in player.hand if is_artificer_junk(card))
        affordable = [
            card for card in choices if 0 < state.get_card_cost(player, card) <= junk
        ]
        if not affordable:
            return None
        chosen = self.choose_buy(state, affordable + [None])
        if chosen is not None and chosen in affordable:
            return chosen
        return None

    def choose_card_to_topdeck_for_scheme(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Card | None:
        """Scheme: Action in play to put on the deck at Clean-up, or None."""
        if not choices:
            return None
        return max(
            choices,
            key=lambda c: (c.cost.coins, c.stats.cards, c.stats.actions, c.name),
        )

    # =================================================================
    # Menagerie expansion AI hooks
    # =================================================================
    def should_react_with_black_cat(
        self,
        state: GameState,
        player: PlayerState,
        gainer: PlayerState,
        gained_card: Card,
    ) -> bool:
        """Default: react if a Curse can be given to opponents."""
        return state.supply.get("Curse", 0) > 0

    def should_play_mapmaker(
        self,
        state: GameState,
        player: PlayerState,
        gainer: PlayerState,
        gained_card: Card,
    ) -> bool:
        """Play Mapmaker from hand when anyone gains a Victory card."""
        return True

    def should_play_stowaway(
        self,
        state: GameState,
        player: PlayerState,
        gainer: PlayerState,
        gained_card: Card,
    ) -> bool:
        """Play Stowaway for next turn’s draw when a Duration is gained."""
        return True

    def choose_sleigh_reaction(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> Optional[str]:
        """Accelerate a useful gain, preserving playable Sleigh when costly."""
        return tactical_defaults.sleigh_reaction(state, player, gained_card)

    def choose_scrap_options(
        self, state: GameState, player: PlayerState, n: int
    ) -> list[str]:
        """Pick up to n distinct options for Scrap.

        Default: prefer card, action, coin, buy, silver, horse.
        """
        order = ["card", "action", "coin", "buy", "silver", "horse"]
        return order[:n]

    def should_play_sheepdog(
        self, state: GameState, player: PlayerState, gained_card: Card
    ) -> bool:
        """Default: always play Sheepdog when triggered."""
        return True

    def choose_card_to_exile_for_bounty_hunter(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Prefer dead scoring cards, then preserve Bounty Hunter's +$3.

        Cards in Exile still belong to the player and count at scoring, so
        Victory cards are especially attractive targets: they leave the
        shuffle without sacrificing their points.  Continue exiling them even
        when a same-named copy is already on the mat; keeping dead cards out of
        the deck is generally worth more than chasing the first-copy bonus by
        exiling an engine card.
        """
        if not choices:
            return None

        for target in (
            "Colony",
            "Province",
            "Duchy",
            "Estate",
            "Curse",
            "Copper",
        ):
            for card in choices:
                if card.name == target:
                    return card

        already = {c.name for c in player.exile}
        not_exiled = [c for c in choices if c.name not in already]
        if not_exiled:
            return min(not_exiled, key=lambda c: (c.cost.coins, c.name))
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_exile_for_cardinal(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Cardinal's victim picks which revealed $3-$6 card to Exile.

        Default: give up the cheapest card; a copy can be reclaimed later by
        gaining another one.
        """
        if not choices:
            return None
        return min(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_card_to_invest(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Pick the Action card to Exile with the Invest event.

        Default: the most expensive Action in the Supply.
        """
        if not choices:
            return None
        return max(choices, key=lambda c: (c.cost.coins, c.name))

    def choose_treasures_to_discard_for_hostelry(
        self, state: GameState, player: PlayerState, treasures: list[Card]
    ) -> list[Card]:
        """Default: discard all Coppers in hand."""
        return [c for c in treasures if c.name == "Copper"]

    def should_play_village_green_now(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Default: resolve immediately."""
        return True

    def should_resolve_barge_now(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Compare draw usable this turn with discounted next-turn resources."""
        return tactical_defaults.barge_should_resolve_now(state, player)

    def should_play_falconer(
        self,
        state: GameState,
        player: PlayerState,
        gainer: PlayerState,
        gained_card: Card,
    ) -> bool:
        """Falconer reaction: play it from hand when any player gains a card
        with 2+ types. Default: always (it gains a card to hand)."""
        return True

    def choose_quartermaster_option(
        self,
        state: GameState,
        player: PlayerState,
        mat: list[Card],
        candidates: list[Card],
    ) -> tuple[str, Optional[Card]]:
        """Compose overridable gain/timing hooks; collect one useful card.

        The historical quartermaster_take_all name remains compatible, but
        returns only a timing decision. A combined override can choose any
        stored card and either mode independently.
        """
        if mat and self.quartermaster_take_all(state, player, list(mat)):
            return "take", tactical_defaults.choose_quartermaster_card(player, mat)
        if candidates:
            pick = self.choose_quartermaster_gain(state, player, list(candidates))
            if getattr(pick, "name", None) not in {c.name for c in candidates}:
                pick = tactical_defaults.choose_free_gain(state, player, candidates,
                    FreeGainContext.build(state, player, "Quartermaster", "quartermaster"))
            return "gain", pick
        if mat:
            return "take", tactical_defaults.choose_quartermaster_card(player, mat)
        return "gain", None

    def choose_card_to_exile_for_sanctuary(
        self, state: GameState, player: PlayerState, choices: list[Card]
    ) -> Optional[Card]:
        """Default: exile a junk card if any."""
        if not choices:
            return None
        for junk in ("Curse", "Estate", "Copper"):
            for c in choices:
                if c.name == junk:
                    return c
        return None

    def should_gain_silver_for_wayfarer(
        self, state: GameState, player: PlayerState
    ) -> bool:
        """Default: gain a Silver."""
        return True

    def should_gain_copy_with_kiln(
        self, state: GameState, player: PlayerState, played_card: Card
    ) -> bool:
        """Default: only gain copies of useful cards (cost >= 3, not Curse)."""
        if played_card.name == "Curse":
            return False
        if played_card.cost.coins < 3:
            return False
        return True

    def choose_name_for_pursue(
        self, state: GameState, player: PlayerState
    ) -> str:
        """Default: name the most-frequent junk card in your deck or 'Curse'."""
        from collections import Counter

        counts: Counter = Counter()
        for c in player.deck:
            if c.name in ("Curse", "Estate", "Copper", "Hovel", "Overgrown Estate"):
                counts[c.name] += 1
        if counts:
            return counts.most_common(1)[0][0]
        return "Curse"
