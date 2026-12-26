import copy
import os
import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal, Optional

from dominion.cards.base_card import Card, CardType
from dominion.ai import tactical_defaults
from dominion.cards.printed_coin_instructions import ACTIONS_WITH_PRINTED_COINS
from dominion.cards.registry import get_all_card_names, get_card
from dominion.cards.split_pile import SplitPileMixin
from dominion.game.player_state import PlayerState


# Mid-turn safety cap. Real Dominion turns rarely exceed a few hundred plays
# even with aggressive engines; this bound is far above legitimate play and
# fires only on runaway loops (self-replenishing actions, evolved genomes
# that exploit unbounded composition, future card-impl bugs). When hit, the
# phase aborts with PhaseStepLimitExceeded, which the trainer's existing
# exception handler scores as -inf — so the GA naturally selects against
# pathological genomes instead of hanging the worker process.
PHASE_STEP_LIMIT = 10000
GAME_TURN_LIMIT = 100


class PhaseStepLimitExceeded(RuntimeError):
    """Raised when a phase's main loop exceeds PHASE_STEP_LIMIT iterations.

    Indicates a runaway mid-turn loop — e.g. a card whose play replenishes
    the hand and Actions without bound, or an evolved strategy that
    composes such effects. Catchable so simulation harnesses can mark the
    offending genome as a loss rather than crashing.
    """


@dataclass
class GameState:
    players: list[PlayerState]
    supply: dict[str, int] = field(default_factory=dict)
    ordered_supply_piles: dict[tuple, list[str]] = field(default_factory=dict)
    loot_pile: list[Card] | None = field(default=None, init=False)
    black_market_deck: list[str] = field(default_factory=list)
    trash: list[Card] = field(default_factory=list)
    events: list = field(default_factory=list)
    # Wayfarer follows gains by any player, including off-turn reactions.
    last_non_wayfarer_gain: str | None = field(default=None, init=False)
    projects: list = field(default_factory=list)
    ways: list = field(default_factory=list)
    allies: list = field(default_factory=list)
    landmarks: list = field(default_factory=list)
    current_player_index: int = 0
    # Index of the player whose turn it is while an off-turn Reaction play
    # (Falconer, Black Cat, Caravan Guard, ...) temporarily makes the reactor
    # ``current_player``; None outside such plays. See ``turn_player``.
    reaction_turn_player_index: int | None = None
    # True while a Way's instruction proxy runs (Chameleon on the played
    # card, Mouse on the set-aside card). ``Card.on_play`` then skips the
    # per-play side effects that belong to the card actually played, which
    # ``_resolve_action_text`` applies once afterwards (external bonuses:
    # pile tokens and Champion; Urchin reactions). Nested plays reset it;
    # see ``_resolve_action_text``.
    _way_proxy_play_active: bool = False
    phase: str = "start"
    turn_number: int = 1
    extra_turn: bool = False
    copper_value: int = 1
    trade_route_tokens_on_piles: dict[str, bool] = field(default_factory=dict)
    trade_route_mat_tokens: int = 0
    baker_in_supply: bool = False
    footpad_in_game: bool = field(default=False, init=False)
    hex_deck: list[str] = field(default_factory=list)
    hex_discard: list[str] = field(default_factory=list)
    # Nocturne: Boons deck (analogous to Hexes)
    boons_deck: list[str] = field(default_factory=list)
    boons_discard: list[str] = field(default_factory=list)
    # Druid sets aside three random Boons at the start of the game; the
    # active player may receive any one of them when playing Druid.
    druid_boons: list[str] = field(default_factory=list)
    wild_hunt_pile_tokens: int = 0
    farmers_market_pile_tokens: int = 0
    temple_pile_tokens: int = 0
    tireless_piles: set = field(default_factory=set)  # card names with Tireless trait
    embargo_tokens: dict[str, int] = field(default_factory=dict)
    # Empires Tax: pile_name -> debt tokens currently on the pile.
    tax_tokens: dict[str, int] = field(default_factory=dict)
    # Adventures: per-pile-per-player tokens, keyed by (player_index, pile_name).
    pile_tokens: dict[tuple, set] = field(default_factory=dict)

    # Dark Ages: ordered piles where the top card matters (Ruins, Knights).
    # ``pile_order[name]`` is a list of card-name strings; the top of the pile
    # is the LAST element. Pulling from these piles always pops the top.
    pile_order: dict[str, list[str]] = field(default_factory=dict)
    # Plunder Traits: per-game one trait modifies one Kingdom pile.
    trait_piles: dict = field(default_factory=dict)  # trait_name -> pile_name
    pile_traits: dict = field(default_factory=dict)  # pile_name -> trait_name
    hasty_set_aside: dict = field(default_factory=dict)  # PlayerState id -> list[Card]
    patient_mat: dict = field(default_factory=dict)  # PlayerState id -> list[Card]
    # Plunder card / event state hooks
    enlarge_pending: dict = field(default_factory=dict)
    rush_pending: dict = field(default_factory=dict)
    mirror_pending: dict = field(default_factory=dict)

    # Rising Sun: Prophecies and Sun tokens
    prophecy: object = None
    sun_tokens: int = 0
    riverboat_set_aside: object = None  # Card set aside at game start for Riverboat
    harsh_winter_debt: dict = field(default_factory=dict)  # pile_name → debt tokens
    # Names of the Kingdom card piles (and their split-pile partners) used at
    # game setup. Tracked separately from the supply because Divine Wind
    # needs to remove only those piles, not non-Kingdom support piles like
    # Ruins, Spoils, or Horse.
    original_kingdom_pile_names: set = field(default_factory=set)

    # Names of piles in ``self.supply`` that are non-Supply (e.g. Cornucopia
    # Tournament Prizes). These are excluded from the three-empty-piles
    # game-end condition because emptying a non-Supply pile is not, by the
    # rules, an empty Supply pile.
    non_supply_pile_names: set = field(default_factory=set)

    # Cornucopia: Young Witch designates an extra $2/$3 Kingdom pile as the
    # Bane. A card from that pile, revealed from hand, blocks a Young Witch
    # attack against the holder.
    bane_card_name: str = ""

    # Cornucopia & Guilds 2E: Ferryman designates a $3/$4 Kingdom pile at
    # game start. Whenever Ferryman is gained, the player gains a copy of
    # the current top of that pile.
    # ``ferryman_card_name`` is the initial top (for display / tests).
    # ``ferryman_pile_order`` is the ordered list of names in the pile so
    # split piles can keep gaining from the lower half once the top empties.
    ferryman_card_name: str = ""
    ferryman_pile_order: list = field(default_factory=list)

    # Renaissance: Artifacts. Populated by ``initialize_game`` when the
    # corresponding Kingdom card is in the supply.
    artifacts: dict = field(default_factory=dict)

    # Renaissance Fleet project: the set of players who own Fleet at game
    # end. They (and only they) take an extra round of turns.
    fleet_extra_round_active: bool = False
    fleet_extra_players: list = field(default_factory=list)
    # Scenario-level discount applied to every card for the whole game.
    setup_card_cost_reduction: int = 0

    def __post_init__(self):
        """Initialize with default logger that prints to console."""
        self.logger = None
        self.log_callback = self._default_log_handler
        self.logs = []
        # Provide a back-reference so PlayerState methods (notably
        # ``get_victory_points``) can find Allies / Landmarks even when
        # callers don't pass ``game_state`` explicitly. Some tests construct
        # GameState with placeholder ``None`` players, so be defensive.
        for _player in self.players:
            if _player is not None:
                try:
                    _player.game_state = self
                except AttributeError:
                    pass

    def __deepcopy__(self, memo):
        """Deep-copy the game state with exclusions for simulated buys."""
        cls = type(self)
        new = cls.__new__(cls)
        memo[id(self)] = new

        for player in self.players:
            ai = getattr(player, "ai", None)
            if ai is not None:
                memo[id(ai)] = ai

        for key, value in self.__dict__.items():
            if key in ("logger", "_direct_game"):
                setattr(new, key, None)
            elif key == "log_callback":
                new.log_callback = lambda *_: None
            else:
                new.__dict__[key] = copy.deepcopy(value, memo)
        # These ownership maps use object IDs rather than player indices.
        # Rebind their keys to the copied players for scoring and simulation.
        player_ids = {id(old): id(clone) for old, clone in zip(self.players, new.players)}
        for name in ("hasty_set_aside", "patient_mat", "mirror_pending"):
            new.__dict__[name] = {
                player_ids.get(key, key): cards
                for key, cards in new.__dict__[name].items()
            }
        return new

    def gain_destination(self, card):
        return getattr(self, "_gain_destinations", {}).get(card)

    def gain_is_movable(self, player, card):
        """Whether the original gain still occupies its initial owned zone."""
        zone = self.gain_destination(card)
        return (zone is not None and card in zone
                and (zone is not player.deck or zone[-1] is card)
                and any(zone is z for z in (
                    player.hand, player.deck, player.discard, player.pending_gain_set_aside
                )))

    def _cover_gained_deck_top(self, player, incoming):
        """A gained deck card stops moving once another card covers it."""
        if player.deck and player.deck[-1] is not incoming:
            destinations = getattr(self, "_gain_destinations", {})
            top = player.deck[-1]
            if destinations.get(top) is player.deck:
                destinations[top] = None

    def opponents_in_order(self, player):
        index = self.players.index(player)
        return self.players[index + 1 :] + self.players[:index]

    def register_allies_gain_effect(self, card, kind, targets=None):
        player = self.current_player
        if not hasattr(player, "allies_gain_effects"):
            player.allies_gain_effects = []
        player.allies_gain_effects.append((kind, card, list(targets or [])))

    def _resolve_allies_gain_effects(self, player, gained, effects, gained_cost):
        from ..cards.allies._rules import discard

        for kind, card, targets in effects:
            if kind == "guildmaster":
                player.favors += 1
            elif kind == "galleria":
                cost = gained_cost
                if cost.coins in (3, 4) and not cost.potions and not cost.debt:
                    player.buys += 1
            elif kind == "skirmisher" and gained.is_attack:
                for target in targets:
                    discard(self, target, max(0, len(target.hand) - 3), "skirmisher")

    def top_supply_card(self, name):
        from .supply_piles import stack

        cards = stack(self, name)
        return cards[-1] if cards else None

    def supply_pile_key(self, name):
        from .supply_piles import pile_members

        try:
            card = get_card(name)
        except ValueError:
            return name  # Custom/test cards need no registered pile metadata.
        if card.is_knight and "Knights" in self.supply:
            return "Knights"
        if card.is_ruins and "Ruins" in self.supply:
            return "Ruins"
        return pile_members(self, name)[0]

    def pile_trait(self, name):
        if not self.pile_traits:
            return None
        return self.pile_traits.get(self.supply_pile_key(name))

    def notify_supply_removal(self, name):
        """Resolve pile depletion for removals that do not cause a gain."""
        if self.supply.get(name) == 0 and self.players:
            from .duration_triggers import resolve_removal

            resolve_removal(self, name)

    def take_top_supply_card(self, pile, *, for_gain=False):
        """Remove the exposed card. Gains resolve depletion in their gain menu."""
        name = self.top_supply_card(pile)
        if name is None:
            return None
        card = get_card(name)
        count_key = self._resolve_changeling_pile_name(card)
        if count_key is None or self.supply.get(count_key, 0) <= 0:
            return None
        self.supply[count_key] -= 1
        if count_key in self.pile_order:
            self.pile_order[count_key].pop()
        if not for_gain:
            self.notify_supply_removal(count_key)
        return card

    def rotatable_supply_piles(self):
        return list(
            dict.fromkeys(
                self.supply_pile_key(n)
                for n in self.supply
                if n not in self.non_supply_pile_names
            )
        )

    def rotate_supply_pile(self, name):
        from .supply_piles import rotate

        if name in self.supply and name not in self.non_supply_pile_names:
            rotate(self, name)

    def set_logger(self, logger):
        """Set the game logger instance."""
        self.logger = logger
        self.log_callback = self._log_handler

    def _default_log_handler(self, message: str):
        """Default handler that just prints to console."""
        print(message)
        self.logs.append(message)

    def _log_handler(self, message):
        """Handle different types of log messages."""
        if isinstance(message, tuple):
            msg_type = message[0]
            if msg_type == "turn_header":
                # (turn_header, player_name, turn_number, resources)
                self.logger.log_turn_header(message[1], message[2], message[3])
            elif msg_type == "action":
                # (action, player_name, action_str, context)
                self.logger.log_action(message[1], message[2], message[3])
            elif msg_type == "supply_change":
                # (supply_change, card_name, count, remaining)
                self.logger.log_supply_change(message[1], message[2], message[3])
            elif msg_type == "turn_summary":
                # (turn_summary, player_name, actions_played, cards_bought, coins_available)
                self.logger.log_turn_summary(message[1], message[2], message[3], message[4])
        else:
            # Plain string log line (game-over notices, kingdom listings, etc.)
            if self.logger:
                # Only write to file logger if enabled; avoid stdout spam
                if self.logger.should_log_to_file:
                    self.logger.file_logger.info(message)
            else:
                print(message)
            self.logs.append(message)

    @property
    def current_player(self) -> PlayerState:
        return self.players[self.current_player_index]

    @property
    def turn_player(self) -> PlayerState:
        """The player whose turn it is.

        Equals ``current_player`` except while
        ``play_action_from_hand_indirectly`` resolves an off-turn Reaction, when
        ``current_player`` is the reactor so the card's effect applies to its
        owner. "Your turn" / "your Buy phase" checks (Messenger) must use this.
        """
        if self.reaction_turn_player_index is not None:
            return self.players[self.reaction_turn_player_index]
        return self.current_player

    def _warlord_action_name(self, player: PlayerState, card: Card) -> str | None:
        return card.name if self.is_action(card) else None

    def _cards_in_play_named(self, player: PlayerState, name: str) -> int:
        return sum(card.name == name for card in dict.fromkeys(player.in_play))

    def _warlord_blocks_action_play(
        self,
        player: PlayerState,
        card: Card,
        *,
        card_already_in_play: bool = False,
    ) -> bool:
        action_name = self._warlord_action_name(player, card)
        if action_name is None:
            return False
        if getattr(player, "warlord_restriction_count", 0) <= 0:
            return False
        limit = 3 if card_already_in_play else 2
        return self._cards_in_play_named(player, action_name) >= limit

    def _voyage_can_play_from_hand(self, player: PlayerState) -> bool:
        remaining = getattr(player, "voyage_cards_from_hand_remaining", None)
        return remaining is None or remaining > 0

    def _record_voyage_play_from_hand(self, player: PlayerState) -> None:
        remaining = getattr(player, "voyage_cards_from_hand_remaining", None)
        if remaining is not None:
            player.voyage_cards_from_hand_remaining = max(0, remaining - 1)

    def _refund_voyage_play_from_hand(self, player: PlayerState) -> None:
        remaining = getattr(player, "voyage_cards_from_hand_remaining", None)
        if remaining is not None:
            player.voyage_cards_from_hand_remaining = min(3, remaining + 1)

    def move_card_from_hand_to_play(self, player: PlayerState, card: Card) -> bool:
        if card not in player.hand:
            return False
        if not self._voyage_can_play_from_hand(player):
            return False
        player.hand.remove(card)
        self._record_voyage_play_from_hand(player)
        player.in_play.append(card)
        return True

    def play_action_from_hand_indirectly(
        self, player: PlayerState, card: Card
    ) -> bool:
        """Move ``card`` from ``player``'s hand into play and resolve it as
        ``player``, even off-turn (Reactions: Sheepdog, Black Cat, Caravan
        Guard, Weaver, Falconer, Trail)."""
        if not self.move_card_from_hand_to_play(player, card):
            return False
        return self.play_action_as_owner_indirectly(
            player, card, blocked_return_zone=player.hand
        )

    def play_action_from_zone_indirectly(
        self, player: PlayerState, card: Card, zone: list[Card]
    ) -> bool:
        """Move ``card`` from ``zone`` (discard, deck, trash, ...) into play and
        resolve it as ``player``. Reaction plays that do not start in hand
        (Trail from the discard pile or trash, Weaver from the discard pile,
        Berserker on gain) use this so they get the same bookkeeping and Way
        offer as every other indirect play."""
        if zone is player.hand:
            return self.play_action_from_hand_indirectly(player, card)
        if card not in zone:
            return False
        zone.remove(card)
        player.in_play.append(card)
        return self.play_action_as_owner_indirectly(
            player, card, blocked_return_zone=zone
        )

    def play_action_as_owner_indirectly(
        self,
        player: PlayerState,
        card: Card,
        *,
        blocked_return_zone: list[Card] | None = None,
    ) -> bool:
        """Resolve ``card`` (already in play) with ``player`` as
        ``current_player`` so the effect applies to its owner, restoring the
        real turn player afterwards."""
        original_index = self.current_player_index
        original_turn_index = self.reaction_turn_player_index
        is_players_turn = self.turn_player is player
        try:
            self.current_player_index = self.players.index(player)
        except ValueError:
            return self.play_action_indirectly(
                player,
                card,
                blocked_return_zone=blocked_return_zone,
                apply_enchantress=is_players_turn,
            )
        if not is_players_turn and original_turn_index is None:
            # Remember the real turn player so "your Buy phase" effects on
            # cards the reactor gains (Messenger) do not fire for the reactor.
            self.reaction_turn_player_index = original_index
        try:
            return self.play_action_indirectly(
                player,
                card,
                blocked_return_zone=blocked_return_zone,
                apply_enchantress=is_players_turn,
            )
        finally:
            self.current_player_index = original_index
            self.reaction_turn_player_index = original_turn_index

    def play_supply_action(self, player: PlayerState, owner: Card, proxy: Card) -> bool:
        """Play a virtual Supply target and retain its physical Command.

        The instruction object may enter a Duration queue and hold real
        set-aside cards, but it never enters a physical zone or counts as
        owned. Queue changes include Durations played by nested multipliers.
        """
        proxy.virtual_supply_play = True
        proxy.virtual_supply_owner = owner
        before = Counter(player.duration + player.multiplied_durations)
        try:
            return self.play_action_indirectly(player, proxy)
        finally:
            self._attach_supply_duration_targets(player, owner, proxy, before)
            # Cargo Ship registers a rest-of-turn instruction now, and only
            # schedules its Duration after it sets aside an actual gain.
            if getattr(proxy, "waiting_for_gain", False):
                player.virtual_gain_effects.append(proxy)

    def _attach_supply_duration_targets(self, player, owner, proxy, before):
        """Link instructions created by an initial or delayed virtual play."""
        after = Counter(player.duration + player.multiplied_durations)
        targets = getattr(owner, "duration_targets", [])
        added = list(after - before) + getattr(proxy, "duration_targets", [])
        if getattr(proxy, "waiting_for_gain", False):
            added.append(proxy)
        for target in added:
            if target not in targets:
                targets.append(target)
        owner.duration_targets = targets

    def _claim_noncommand_replays(self, player: PlayerState, card: Card) -> list:
        if not self.is_action(card) or self.is_command(card):
            return []
        owners = list(player.flagship_pending)
        player.flagship_pending.clear()
        for owner in owners:
            if owner in player.duration:
                player.duration.remove(owner)
        stamp, turn_owner = player.daimyo_turn, self.turn_player
        if stamp is None and player is not turn_owner:
            return owners  # Preserve legacy manually configured off-turn counters.
        active = stamp is None or (
            stamp[:2] == (self.turn_number, turn_owner.turns_taken) and stamp[2] is turn_owner
        )
        count = player.daimyo_pending if active else 0
        player.daimyo_pending = 0
        sources, player.daimyo_sources = player.daimyo_sources, []
        player.daimyo_turn = None
        owners.extend(sources[:count])
        # Compatibility with callers configuring pending counts directly.
        owners.extend([None] * max(0, count - len(sources)))
        return owners

    def _retain_replay_owners(self, player, owners, card, before, inheritance_play=None):
        for owner in owners:
            if owner is None or owner not in player.in_play:
                continue
            if inheritance_play is not None:
                targets = getattr(owner, "duration_targets", [])
                if inheritance_play not in targets:
                    targets.append(inheritance_play)
                owner.duration_targets = targets
            else:
                self._attach_supply_duration_targets(player, owner, card, before)

    def _replay_claimed_actions(self, player, card, owners, *, inheritance_play=None, treasure=False):
        for owner in owners:
            before = Counter(player.duration + player.multiplied_durations)
            if treasure:
                self.play_treasure_indirectly(player, card)
            else:
                self.play_action_indirectly(player, card, inheritance_play=inheritance_play)
            self._retain_replay_owners(player, [owner], card, before, inheritance_play)

    def play_action_indirectly(
        self,
        player: PlayerState,
        card: Card,
        *,
        blocked_return_zone: list[Card] | None = None,
        apply_enchantress: bool | None = None,
        suppress_instructions: bool = False,
        shared_play_hooks: bool = True,
        inheritance_play=None,
    ) -> bool:
        """Resolve a single Action play that originates outside the main
        action-phase loop, applying the bookkeeping that loop would.

        Used by replay helpers (Throne Room, King's Court, Procession, Crown,
        Royal Carriage, Mastermind) and by reveal-and-play helpers (Vassal,
        Golem, Ghost, Conclave, Necromancer). Each *play* — including each
        replay by a multiplier — must:

        - bump ``player.actions_this_turn`` / ``player.actions_played`` so
          cards keying off "Actions played this turn" (Conspirator, Peddler)
          see the correct count
        - offer a Way when the kingdom has any, then call ``way.apply`` or
          ``card.on_play`` (or Enchantress's substitute effect)
        - fire Prophecy hooks (Rising Sun: Great Leader, Approaching Army)
        - fire Ally on-play hooks (League of Shopkeepers, etc.)
        - fire Tavern "action_played" triggers (Coin of the Realm,
          Royal Carriage)

        The caller is still responsible for moving the card into ``in_play``
        beforehand and for any helper-specific bookkeeping (e.g. Procession
        trashes the multiplied card after both replays). If Warlord blocks a
        freshly moved card, ``blocked_return_zone`` lets the caller preserve
        that card's source-zone semantics. ``apply_enchantress`` defaults to
        whether this is the player's own turn; off-turn Reaction plays are not
        covered by Enchantress. For dual-type plays, the Treasure helper
        owns shared observers and can suppress instructions under Highwayman
        while retaining Action counters and Action-specific observers.
        """
        if apply_enchantress is None:
            apply_enchantress = self.current_player is player
        card_was_in_play = card in player.in_play
        check_warlord = blocked_return_zone is player.hand
        if check_warlord and self._warlord_blocks_action_play(
            player,
            card,
            card_already_in_play=card_was_in_play,
        ):
            if blocked_return_zone is not None and card in player.in_play:
                player.in_play.remove(card)
            if blocked_return_zone is not None and card not in blocked_return_zone:
                blocked_return_zone.append(card)
            if blocked_return_zone is player.hand:
                self._refund_voyage_play_from_hand(player)
            self.log_callback(
                (
                    "action",
                    player.ai.name,
                    f"cannot play {card} due to Warlord",
                    {"card": card.name},
                )
            )
            return False
        landings = self._begin_card_play(player, card)
        replay_owners = self._claim_noncommand_replays(player, card) if shared_play_hooks else []
        harbor_pending = getattr(player, "harbor_village_pending", 0)
        player.harbor_village_pending = 0
        coins_before_action = player.coins
        player.actions_this_turn += 1
        player.actions_played += 1
        # Reserve the first Action before its instructions play other cards.
        # The replay still resolves after those instructions finish.
        citadel_replay = shared_play_hooks and self._claim_citadel_replay(player, card)
        if shared_play_hooks:
            self._maybe_kiln_gain(player, card)
            suppress_instructions = suppress_instructions or self._highwayman_blocks_treasure(player, card)
        if suppress_instructions:
            self._apply_external_play_bonuses(player, card)
            self._fire_urchin_reaction(player, card)
        else:
            if (
                apply_enchantress
                and self.is_action(card)
                and getattr(player, "enchantress_active", False)
                and not getattr(player, "enchantress_used_this_turn", False)
            ):
                player.enchantress_used_this_turn = True
                self.draw_cards(player, 1)
                player.actions += 1
                self.log_callback(
                    (
                        "action",
                        player.ai.name,
                        f"is enchanted while playing {card} (gets +1 Card +1 Action instead)",
                        {},
                    )
                )
                self._fire_urchin_reaction(player, card)
            else:
                # Menagerie Ways: "when you play an Action card, you may instead
                # follow the Way's instructions" applies to every play, so each
                # Throne Room replay, Vassal play and off-turn Reaction play gets
                # its own independent offer, mirroring the action-phase loop.
                # That includes plays of a card that is not in play: virtual
                # plays (Riverboat's set-aside card, Necromancer's trashed card,
                # Captain's Supply proxy) and Throne Room replays after a Way
                # already moved the card. The offer is not gated on the zone;
                # instead the Ways that move the played card (Turtle, Horse,
                # Butterfly, Worm) no-op the move when it is not in play, per the
                # rulebook ("it stays set aside, even if it has instructions on
                # it that would move it").
                self._resolve_play_with_decision_context(
                    player, card, lambda: self._resolve_action_text(player, card),
                    harbor_pending=harbor_pending, coins_before=coins_before_action,
                )
        if harbor_pending and player.coins > coins_before_action:
            player.coins += harbor_pending
        training_pile = getattr(player, "training_pile", None)
        if training_pile and self.supply_pile_key(card.name) == self.supply_pile_key(training_pile):
            player.coins += 1
        self._finish_landing_parties(player, landings)
        self.fire_prophecy_action_hooks(player, card)
        if shared_play_hooks:
            self.fire_ally_play_hooks(player, card)
        self._call_tavern_triggers(player, "action_played", card)
        # Renaissance Citadel: if this is the turn's first Action play
        # (the helper checks citadel_used + project ownership), replay
        # the card. Centralised here so every indirect-play caller —
        # Captain, Ghost, Riverboat, Royal Carriage, Throne Room et al
        # — funnels through the same Citadel trigger.
        if shared_play_hooks:
            self._maybe_citadel_replay(player, card, claimed=citadel_replay)
        self._replay_claimed_actions(player, card, replay_owners, inheritance_play=inheritance_play)
        return True

    def _resolve_play_with_decision_context(
        self, player, card, resolve, *, harbor_pending=0, coins_before=None,
        harbor_after_followups=False
    ):
        """Expose this play's guaranteed follow-ups without applying them early."""
        previous = getattr(self, "_decision_play_context", None)
        self._decision_play_context = {
            "player": player, "card": card, "followups": True,
            "harbor_pending": harbor_pending, "coins_before": coins_before,
            "harbor_after_followups": harbor_after_followups,
        }
        try:
            return resolve()
        finally:
            self._decision_play_context = previous

    def _resolve_action_text(self, player: PlayerState, card: Card) -> None:
        """Resolve one play of ``card``: offer a Way if the kingdom has any,
        then run the Way's text or the card's own.

        Shared by ``play_action_indirectly`` and Citadel's replay so that
        every play — including a replay of a card whose first play already
        chose a Way — gets its own independent offer.
        """
        # This is its own play, so it applies its own bonuses and reactions
        # even when it is nested inside a Way proxy that suppressed them
        # (Way of the Mouse with a set-aside Throne Room playing a Smithy
        # from hand).
        outer_proxy_active = self._way_proxy_play_active
        self._way_proxy_play_active = False
        try:
            way = None
            if self.ways and self.is_action(card):
                way = player.ai.choose_way(self, card, self.ways + [None])
            if way:
                self.log_callback(
                    (
                        "action",
                        player.ai.name,
                        f"plays {card} using {way.name}",
                        {"card": card.name, "way": way.name},
                    )
                )
                self._apply_way_text(player, card, way)
            elif (
                self.prophecy is not None
                and self.prophecy.is_active
                and self.prophecy.name == "Enlightenment"
                and self.phase == "action"
                and self.is_treasure(card)
            ):
                self.draw_cards(player, 1)
                if not player.ignore_action_bonuses:
                    player.actions += 1
                self._apply_external_play_bonuses(player, card)
                self._fire_urchin_reaction(player, card)
            else:
                card.on_play(self)
        finally:
            self._way_proxy_play_active = outer_proxy_active

    def _apply_way_text(self, player: PlayerState, card: Card, way) -> None:
        """Resolve one play of ``card`` using ``way``'s instructions instead of
        its own: arm the proxy flag for on_play-proxy Ways (Chameleon, Mouse),
        apply the Way, then apply the per-play side effects that belong to the
        card actually played (external bonuses, Urchin).

        Shared by ``_resolve_action_text`` and the action-phase loop so a Way
        play from hand and a Way play through the helper get the same
        treatment. Self-contained: the flag is restored to its previous value
        afterwards, whatever the caller left it at.
        """
        # A Way that runs an on_play as its instruction proxy
        # (Chameleon on the played card, Mouse on the set-aside
        # card; ``Way.uses_on_play_proxy``) must not apply the
        # per-play bonuses or fire play reactions there; both
        # belong to ``card`` and are applied once below. The first
        # on_play the Way invokes consumes the flag (Card.on_play
        # clears it before running its text), so plays nested
        # inside the proxy's own instructions (Herald revealing an
        # Action, Counterfeit, Storyteller) are real plays and keep
        # their side effects. Every other Way runs with the flag
        # clear: its instructions never invoke a proxy on_play, so
        # any play they trigger indirectly (Butterfly's, Rat's or
        # Worm's gain reaching Innovation, which plays the gained
        # Action directly) is a real play that keeps its own
        # bonuses and reactions.
        if getattr(way, "uses_on_play_proxy", False):
            previous = self._way_proxy_play_active
            self._way_proxy_play_active = True
            try:
                way.apply(self, card)
            finally:
                self._way_proxy_play_active = previous
        else:
            way.apply(self, card)
        # A Way replaces the card's instructions, not the play
        # itself. External per-play bonuses (pile tokens on the
        # played card's pile, Champion's +1 Action) belong to the
        # card actually played, exactly once per play, whichever
        # Way replaced its text.
        self._apply_external_play_bonuses(player, card)
        # Likewise an Attack played via a Way is still an Attack
        # play, so Urchins in play still react (on_play, which
        # normally fires them, either did not run or was the
        # suppressed proxy run above). A Mouse whose set-aside card
        # is an Attack does not make a non-Attack play an Attack.
        self._fire_urchin_reaction(player, card)

    def fire_prophecy_action_hooks(self, player: PlayerState, card: Card) -> None:
        """Fire the active Prophecy's after-Action-play hooks for ``card``.

        Used by Continue / Riverboat / Practice and any other code path that
        plays an Action card outside ``handle_action_phase``. The hooks are
        the same ones the action phase loop fires after each Action play
        (Great Leader's +1 Action, Approaching Army's +$1 from Attacks).
        """
        if self.prophecy is None or not self.prophecy.is_active:
            return
        self.prophecy.on_play_action(self, player, card)
        if card.is_attack:
            self.prophecy.on_play_attack(self, player, card)

    def fire_ally_play_hooks(self, player: PlayerState, card: Card) -> None:
        """Fire the active Allies' ``on_play_card`` hooks for ``card``.

        Used by every code path that resolves a card's ``on_play``: the main
        Action / Treasure / Night phase loops as well as nested plays from
        multipliers (Throne Room, King's Court, Procession, Crown, Overlord,
        Mastermind), bonus-play cards (Vassal, Conclave, Imp, Herald,
        Necromancer, Captain, Band of Misfits, Riverboat, Scepter, etc.) and
        gain-and-play effects (Sailor, plunder Loots).

        Without this, Allies like Circle of Witches and Fellowship of Scribes
        only react to the outermost play and silently miss nested plays
        (e.g. Throne-Room-on-Militia would not fire a Circle of Witches
        Curse trigger), and Allies that react to Liaison plays (League of
        Shopkeepers, Plateau Shepherds favor accounting) would undercount.
        """
        if not self.allies:
            return
        for ally in self.allies:
            on_play = getattr(ally, "on_play_card", None)
            if on_play is not None:
                on_play(self, player, card)

    def remove_sun_token(self, count: int = 1) -> None:
        """Omen +1 Sun: remove ``count`` Sun tokens from the active Prophecy.

        When the last token is removed, the Prophecy activates and its rule
        text becomes effective for the rest of the game. No-ops when there is
        no active Prophecy or when tokens have already been depleted.
        """
        if self.prophecy is None:
            return
        if self.sun_tokens <= 0:
            return
        for _ in range(count):
            if self.sun_tokens <= 0:
                break
            self.sun_tokens -= 1
            if self.sun_tokens == 0 and not self.prophecy.is_active:
                self.prophecy.activate(self)
                break

    def initialize_game(
        self,
        ais: list,
        kingdom_cards: list[Card],
        use_shelters: bool = False,
        events: list = None,
        projects: list = None,
        ways: list = None,
        allies: list = None,
        prophecy: object = None,
        riverboat_set_aside: Card = None,
        landmarks: list = None,
        traits: dict[str, str] | None = None,
        card_cost_reduction: int = 0,
    ):
        """Set up the game with given AIs and kingdom cards."""
        self._direct_game = None
        if (not getattr(self, "_battle_managed", False)
                and len(ais) == 2 and any(hasattr(ai, "strategy") for ai in ais)
                and all(getattr(ai, "replayable", True) for ai in ais)
                and os.getenv("PY_OVERLORD_RECORD", "1") != "0"):
            from dominion.simulation.evidence import DirectGame
            self._direct_game = DirectGame(
                kingdom_cards, use_shelters, events, projects, ways, allies, prophecy,
                riverboat_set_aside, landmarks, traits, card_cost_reduction,
            )
        # Reset per-game state on the reused ``GameState`` so artifacts from
        # a prior game can't leak into this one. In particular, a stale
        # trashed Charlatan would otherwise let the live-zone scan in
        # ``charlatan_curse_active`` re-activate Curse-as-Treasure in a
        # Charlatan-free kingdom.
        self._charlatan_seen = False
        self._shaman_seen = False
        self.last_non_wayfarer_gain = None
        self.trash = []
        self.setup_card_cost_reduction = max(0, card_cost_reduction)
        # Create PlayerState objects for each AI
        self.players = [PlayerState(ai) for ai in ais]
        # Provide a back-reference so PlayerState methods (notably
        # ``get_victory_points``) can find Allies / Landmarks even when
        # callers don't pass ``game_state`` explicitly.
        for _player in self.players:
            _player.game_state = self
        # Snapshot the Kingdom selection before setup_supply expands the pile
        # set with split-pile partners. We extend the snapshot with the
        # partner names below since Divine Wind treats a split pile as one
        # Kingdom pile to remove.
        self.original_kingdom_pile_names = {c.name for c in kingdom_cards}
        for c in kingdom_cards:
            if isinstance(c, SplitPileMixin):
                self.original_kingdom_pile_names.add(c.partner_card_name)
            from dominion.cards.allies.wizards import (
                WIZARDS_PILE_ORDER,
                WizardsSplitCard,
            )
            if isinstance(c, WizardsSplitCard):
                self.original_kingdom_pile_names.update(WIZARDS_PILE_ORDER)
            from dominion.cards.allies._split_base import AlliesSplitCard
            if isinstance(c, AlliesSplitCard):
                self.original_kingdom_pile_names.update(c.pile_order)
        self.setup_supply(kingdom_cards)
        self.events = events or []
        if self.loot_pile is None and (
            any(event.name in {"Foray", "Invasion", "Peril", "Looting", "Prosper"} for event in self.events)
            or "Cursed" in (traits or {}).values() or "Cursed" in (traits or {})
        ):
            self._setup_loot()
        self.projects = projects or []
        self.ways = ways or []
        self.allies = allies or []
        self.landmarks = landmarks or []
        for landmark in self.landmarks:
            landmark.setup(self)

        # Rising Sun: a Prophecy is dealt out whenever any Omen card is in the
        # supply. Sun tokens are placed based on player count.
        has_omen = any(card.is_omen for card in kingdom_cards)
        if prophecy is None and has_omen:
            from dominion.prophecies.registry import PROPHECY_TYPES
            if PROPHECY_TYPES:
                prophecy_class = random.choice(list(PROPHECY_TYPES.values()))
                prophecy = prophecy_class()
        if prophecy is not None:
            self.prophecy = prophecy
            tokens_per_count = {2: 5, 3: 8, 4: 10, 5: 12, 6: 13}
            self.sun_tokens = tokens_per_count.get(len(self.players), 5)
            prophecy.setup(self)
            self.log_callback(
                f"Prophecy: {prophecy.name} ({self.sun_tokens} Sun tokens)"
            )

        # Riverboat: a non-Duration Action card costing exactly $5 is set aside
        # at the start of the game and played at the start of the turn after
        # Riverboat is played.
        if riverboat_set_aside is not None:
            self.riverboat_set_aside = riverboat_set_aside
        elif any(c.name == "Riverboat" for c in kingdom_cards):
            self.riverboat_set_aside = self._pick_riverboat_set_aside(kingdom_cards)

        # Nocturne: collect heirlooms from kingdom cards (one Copper per
        # heirloom is swapped at player init).
        heirlooms = [
            getattr(c, "heirloom", None) for c in kingdom_cards
            if getattr(c, "heirloom", None)
        ]

        # Initialize player decks, then apply setup-time traits before the
        # opening hands are drawn.
        for player in self.players:
            player.initialize(
                use_shelters,
                heirlooms=heirlooms,
                draw_starting_hand=False,
            )

        if traits:
            from dominion.traits.registry import apply_trait

            for card_name, trait in traits.items():
                apply_trait(self, trait, card_name)

        for player in self.players:
            player.draw_cards(5)

        # Nocturne: setup Boons-related infrastructure when needed.
        needs_boons = any(
            getattr(c, "uses_boons", False) for c in kingdom_cards
        )
        if needs_boons:
            from dominion.boons import create_boons_deck
            self.boons_deck = create_boons_deck()
            self.boons_discard = []
        # Druid sets aside three Boons regardless of which Boons are persistent.
        if any(c.name == "Druid" for c in kingdom_cards):
            self.setup_druid_boons()
        # Nocturne: extra non-supply piles needed by various cards
        self._setup_nocturne_extras(kingdom_cards)

        if self.baker_in_supply:
            for player in self.players:
                player.coin_tokens += 1

        # Empires Tax setup: when Tax is among the events, place 1 debt token
        # on each Supply pile at game start.
        if any(getattr(ev, "name", None) == "Tax" for ev in (self.events or [])):
            for pile_name in self.rotatable_supply_piles():
                self.tax_tokens[pile_name] = self.tax_tokens.get(pile_name, 0) + 1

        # Renaissance: create the relevant Artifacts when their anchoring
        # Kingdom cards are present. Artifacts start unheld and pass to
        # the active player when an anchor card is played.
        from dominion.artifacts import get_artifact
        artifact_triggers = {
            "Flag Bearer": ["Flag"],
            "Border Guard": ["Horn", "Lantern"],
            "Treasurer": ["Key"],
            "Swashbuckler": ["Treasure Chest"],
        }
        kingdom_names = {c.name for c in kingdom_cards}
        for trigger, names in artifact_triggers.items():
            if trigger in kingdom_names:
                for art_name in names:
                    if art_name not in self.artifacts:
                        self.artifacts[art_name] = get_artifact(art_name)
        # Allies rules: if any Liaison is in the kingdom and the caller did
        # not already specify an Ally, choose a random one. Without an Ally,
        # Liaison cards still grant Favors but those Favors have nothing
        # to spend on.
        has_liaison = any(card.is_liaison for card in kingdom_cards)
        if not self.allies and not has_liaison:
            for name in self.supply:
                if name in self.non_supply_pile_names:
                    continue
                try:
                    card = get_card(name)
                except ValueError:
                    continue  # Custom Kingdom cards need not be registered.
                if card.is_liaison:
                    has_liaison = True
                    break
        if not self.allies and has_liaison:
            from dominion.allies.registry import ALLY_TYPES
            if ALLY_TYPES:
                ally_class = random.choice(list(ALLY_TYPES.values()))
                self.allies = [ally_class()]
                self.log_callback(f"Ally: {self.allies[0].name}")

        # Allies rules: when an Ally is in the game, each player starts with
        # 1 Favor. Without this, Ally abilities can't be activated until a
        # Liaison resolves, which skews early-turn behavior on Ally boards.
        # Importer overrides this: each player gets 5 Favors instead of 1.
        if self.allies:
            base_favors = (
                5 if any(c.name == "Importer" for c in kingdom_cards) else 1
            )
            for player in self.players:
                player.favors += base_favors

        # Create a more readable player list for logging
        player_descriptions = []
        for idx, player in enumerate(self.players, start=1):
            if self.logger:
                friendly = self.logger.format_player_name(player.ai.name)
            else:
                strategy_name = getattr(player.ai.strategy, 'name', 'Unknown Strategy')
                friendly = f"Player {idx} ({strategy_name})"
            player_descriptions.append(friendly)

        self.log_callback("Game initialized with players: " + ", ".join(player_descriptions))
        self.log_callback("Kingdom cards: " + ", ".join(c.name for c in kingdom_cards))

    def _pick_riverboat_set_aside(self, kingdom_cards: list[Card]) -> Card | None:
        """Choose a non-Duration Action card costing exactly $5 not in the supply.

        Used at game setup when Riverboat is in the kingdom and the caller
        didn't pass an explicit set-aside card.
        """
        in_kingdom = {c.name for c in kingdom_cards}
        for name in get_all_card_names():
            if name in in_kingdom:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if not self.is_action(card):
                continue
            if card.is_duration:
                continue
            if getattr(card, "is_event", False) or getattr(card, "is_project", False):
                continue
            if card.cost.coins != 5 or card.cost.debt != 0 or card.cost.potions != 0:
                continue
            return card
        return None

    def _register_kingdom_pile(self, card: Card) -> None:
        """Add a single Kingdom card pile to the supply, including any
        split-pile partner piles and additional piles that the card requires
        (``get_additional_piles`` / ``get_additional_non_supply_piles``).

        Used by ``setup_supply`` for each kingdom card and by
        ``_setup_ferryman_pile`` for the Ferryman-designated pile.

        Note: this helper does NOT replicate engine-level setup that's only
        triggered by the original kingdom list (Black Market deck, Young
        Witch bane, Dark Ages Ruins/Madman/Mercenary, Castles expansion,
        Trade Route tokens, Riverboat pick, Boons/Hexes for Fate/Doom).
        Callers must filter out cards that need that special setup.
        """
        from dominion.cards.allies._split_base import AlliesSplitCard
        from dominion.cards.allies.wizards import (
            WIZARDS_PILE_ORDER,
            WizardsSplitCard,
        )

        self.supply[card.name] = card.starting_supply(self)

        # Split-pile partners.
        if isinstance(card, SplitPileMixin):
            partner = get_card(card.partner_card_name)
            if partner.name not in self.supply:
                self.supply[partner.name] = partner.starting_supply(self)

        if isinstance(card, WizardsSplitCard):
            for partner_name in WIZARDS_PILE_ORDER:
                if partner_name == card.name:
                    continue
                if partner_name not in self.supply:
                    partner = get_card(partner_name)
                    self.supply[partner_name] = partner.starting_supply(self)

        if isinstance(card, AlliesSplitCard):
            for partner_name in card.pile_order:
                if partner_name == card.name:
                    continue
                if partner_name not in self.supply:
                    partner = get_card(partner_name)
                    self.supply[partner_name] = partner.starting_supply(self)

        for name, count in card.get_additional_piles().items():
            if name not in self.supply:
                self.supply[name] = count

        for name, count in card.get_additional_non_supply_piles().items():
            if name not in self.supply:
                self.supply[name] = count
            self.non_supply_pile_names.add(name)

    def setup_supply(self, kingdom_cards: list[Card]):
        """Set up the initial supply piles."""
        # Reset latches that depend on supply contents. Pairing the reset
        # with the set (at the bottom of this method) means callers using
        # ``setup_supply`` directly — e.g. tests rebuilding a kingdom on the
        # same ``GameState`` — don't leak the prior setup's Charlatan or
        # Shaman flags.
        self._charlatan_seen = False
        self._shaman_seen = False
        self.loot_pile = None
        self.ordered_supply_piles = {}
        self.non_supply_pile_names = set()
        self.ferryman_card_name = ""
        self.ferryman_pile_order = []
        # Add basic cards with proper counts
        copper_card = get_card("Copper")
        silver_card = get_card("Silver")
        gold_card = get_card("Gold")
        estate_card = get_card("Estate")
        duchy_card = get_card("Duchy")
        province_card = get_card("Province")
        curse_card = get_card("Curse")

        copper_supply = copper_card.starting_supply(self) - (7 * len(self.players))

        basic_cards = {
            "Copper": max(0, copper_supply),
            "Silver": silver_card.starting_supply(self),
            "Gold": gold_card.starting_supply(self),
            "Estate": estate_card.starting_supply(self),
            "Duchy": duchy_card.starting_supply(self),
            "Province": province_card.starting_supply(self),
            "Curse": max(0, curse_card.starting_supply(self)),
        }

        self.supply = dict(basic_cards)
        self.baker_in_supply = False
        # Add kingdom cards
        for card in kingdom_cards:
            self._register_kingdom_pile(card)
            if card.name == "Baker":
                self.baker_in_supply = True

        # Empires Castles: any Castle in the kingdom expands the pile to all
        # 8 distinct Castle cards, each with player-count-aware supply.
        from dominion.cards.empires.castles import CASTLE_ORDER
        if any(c.name in CASTLE_ORDER for c in kingdom_cards):
            for name in CASTLE_ORDER:
                castle = get_card(name)
                self.supply[name] = castle.starting_supply(self)
                self.original_kingdom_pile_names.add(name)

        if any(card.name == "Trade Route" for card in kingdom_cards):
            self.trade_route_tokens_on_piles = {}
            self.trade_route_mat_tokens = 0
            # Pile types come from the randomizer, not buried cards.
            for name in self.rotatable_supply_piles():
                card = get_card(name)
                if card.is_victory:
                    self.trade_route_tokens_on_piles[name] = True
        else:
            self.trade_route_tokens_on_piles = {}
            self.trade_route_mat_tokens = 0

        if any(card.name == "Black Market" for card in kingdom_cards):
            self._prepare_black_market_deck(kingdom_cards)
        else:
            self.black_market_deck = []

        # Alchemy: add the Potion treasure to the basic Supply (16 copies)
        # whenever a potion-cost card is reachable this game — either as a
        # kingdom pile, OR via the Black Market deck (which is built from
        # all unused registered cards and may include Alchemy actions even
        # when no kingdom card requires Potion).
        needs_potion = any(c.cost.potions > 0 for c in kingdom_cards)
        if not needs_potion and self.black_market_deck:
            for bm_name in self.black_market_deck:
                try:
                    if get_card(bm_name).cost.potions > 0:
                        needs_potion = True
                        break
                except ValueError:
                    continue
        if needs_potion and "Potion" not in self.supply:
            potion_card = get_card("Potion")
            self.supply["Potion"] = potion_card.starting_supply(self)
            # Black Market's deck was built from cards "not in supply" before
            # Potion was added; Potion may therefore be sitting in the deck
            # alongside the new Supply pile. That would create a second
            # source of Potion (effectively 17) and double-decrement bugs
            # via gain_card(..., from_supply=True) on BM purchase. Strip it
            # out now that Potion is a normal Supply pile.
            self.black_market_deck = [
                name for name in self.black_market_deck if name != "Potion"
            ]

        # Cornucopia: Young Witch designates a Bane Kingdom pile costing $2 or
        # $3. If one of the already-chosen Kingdom cards qualifies, use it;
        # otherwise add an extra $2/$3 pile to the Supply.
        if any(card.name == "Young Witch" for card in kingdom_cards):
            self._setup_young_witch_bane(kingdom_cards)

        # Cornucopia & Guilds 2E: Ferryman picks an unused Kingdom pile
        # costing $3 or $4 and sets it aside near the Supply.
        if any(card.name == "Ferryman" for card in kingdom_cards):
            self._setup_ferryman_pile(kingdom_cards)

        self._setup_dark_ages_piles(kingdom_cards)
        loot_sources = {"Wealthy Village", "Pickaxe", "Sack of Loot", "Search", "Jewelled Egg", "Cutthroat"}
        if loot_sources.intersection(self.supply) or loot_sources.intersection(self.black_market_deck):
            self._setup_loot()
        # Footpad's rule survives removal of the pile or the only Black Market copy.
        self.footpad_in_game = "Footpad" in self.supply or "Footpad" in self.black_market_deck

    def _setup_young_witch_bane(self, kingdom_cards: list[Card]) -> None:
        """Designate the Bane card pile required by Young Witch."""

        BASIC_NAMES = {
            "Copper", "Silver", "Gold", "Platinum",
            "Estate", "Duchy", "Province", "Colony", "Curse",
        }

        in_kingdom = [
            c for c in kingdom_cards
            if c.cost.coins in (2, 3)
            and c.cost.potions == 0
            and c.cost.debt == 0
            and c.name != "Young Witch"
            and not getattr(c, "is_event", False)
            and not getattr(c, "is_project", False)
        ]
        if in_kingdom:
            chosen = min(in_kingdom, key=lambda c: (c.cost.coins, c.name))
            self.bane_card_name = chosen.name
            self.original_kingdom_pile_names.add(chosen.name)
            return

        kingdom_names = {c.name for c in kingdom_cards}
        candidate_name: str | None = None
        candidate_card: Card | None = None
        for name in get_all_card_names():
            if name in kingdom_names or name in BASIC_NAMES:
                continue
            if name in self.supply:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins not in (2, 3):
                continue
            if card.cost.potions != 0 or card.cost.debt != 0:
                continue
            if getattr(card, "is_event", False) or getattr(card, "is_project", False):
                continue
            if not card.may_be_bought(self):
                continue
            candidate_name = name
            candidate_card = card
            break

        if candidate_name and candidate_card is not None:
            self.supply[candidate_name] = candidate_card.starting_supply(self)
            self.bane_card_name = candidate_name
            self.original_kingdom_pile_names.add(candidate_name)

    def _setup_ferryman_pile(self, kingdom_cards: list[Card]) -> None:
        """Designate an unused Kingdom card costing $3 or $4 for Ferryman.

        Per the 2E rule, the chosen pile is any unused Kingdom card pile
        costing $3 or $4 — not restricted to Actions, so $3/$4 Kingdom
        Treasures and Victory cards are eligible too.

        Split piles (Allies four-card piles, Wizards, Empires
        SplitPileMixin pairs, Empires Castles) are supported only if the
        chosen card is the TOP of its pile. When a split-pile top is
        picked, ``_register_kingdom_pile`` adds all partner piles for
        internal tracking, but those piles are marked non-Supply and are
        only gainable through Ferryman's gain hook.
        """
        from dominion.cards.allies._split_base import AlliesSplitCard
        from dominion.cards.allies.wizards import (
            WIZARDS_PILE_ORDER,
            WizardsSplitCard,
        )
        from dominion.cards.empires.castles import CASTLE_ORDER
        from dominion.cards.expansions import LOOT_CARD_NAMES
        from dominion.cards.split_pile import SplitPileMixin

        # Non-Kingdom supply piles. Ferryman's setup text is "Choose an
        # unused Kingdom card pile" — basics, the Alchemy Potion, and
        # Plunder Loot are not Kingdom piles and must be skipped even
        # though some of them pass the cost / starting_supply filters.
        BASIC_NAMES = {
            "Copper", "Silver", "Gold", "Platinum",
            "Estate", "Duchy", "Province", "Colony", "Curse",
            "Potion",
            *LOOT_CARD_NAMES,
        }

        # Cards in this set require engine-level setup (Black Market deck,
        # Young Witch bane, Madman/Mercenary/Spoils piles, Tournament Prize
        # piles) that ``setup_supply`` only triggers when the card is in
        # ``kingdom_cards``. Skipping them here avoids leaving them broken
        # when Ferryman picks them after that branch has already run.
        # Cards that need an extra pile via ``get_additional_piles()`` /
        # ``get_additional_non_supply_piles()`` (Death Cart's Ruins, etc.)
        # are filtered programmatically below — they don't need to be in
        # this list.
        SPECIAL_SETUP_NAMES = {
            "Black Market",
            "Young Witch",
            "Hermit",
            "Urchin",
            "Marauder",
            "Tournament",
            # Trade Route seeds tokens onto Victory piles at setup; if it
            # joins the supply later (via Ferryman), the tokens are absent
            # and the card can't earn its coins.
            "Trade Route",
            # Riverboat picks a designated non-Duration Action at game
            # start; that setup runs only for the original kingdom list.
            "Riverboat",
        }

        kingdom_names = {c.name for c in kingdom_cards}
        candidates: list[tuple[str, Card]] = []
        for name in get_all_card_names():
            if name in kingdom_names or name in BASIC_NAMES:
                continue
            if name in SPECIAL_SETUP_NAMES:
                continue
            if name in self.supply:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if card.cost.coins not in (3, 4):
                continue
            if card.cost.potions != 0 or card.cost.debt != 0:
                continue
            if getattr(card, "is_event", False) or getattr(card, "is_project", False):
                continue
            # Split piles: only the top is buyable initially, so only the
            # top is a valid Ferryman pick.
            if isinstance(card, SplitPileMixin) and card.bottom:
                continue
            if isinstance(card, AlliesSplitCard) and name != card.pile_order[0]:
                continue
            if isinstance(card, WizardsSplitCard) and name != WIZARDS_PILE_ORDER[0]:
                continue
            if name in CASTLE_ORDER and name != CASTLE_ORDER[0]:
                continue
            # Castles also need the "expand all 8" engine setup that only
            # runs for the original kingdom list — skip even the top.
            if name in CASTLE_ORDER:
                continue
            if card.is_heirloom:
                # Heirlooms start with 0 copies in the Supply.
                continue
            # Nocturne: cards that bring in Heirloom replacements (Fool ->
            # Lucky Coin, Cemetery -> Haunted Mirror, Shepherd -> Pasture,
            # ...) require initialise-time deck-substitution that the
            # ``initialize_game`` flow only does for the original kingdom
            # list. Picking them via Ferryman would leave the heirloom
            # association stale.
            if getattr(card, "heirloom", None):
                continue
            # Nocturne: Fate cards bring Boons into the game and Doom
            # cards bring Hexes. Both require initialise-time deck setup
            # that only runs from the original kingdom list, so a
            # Ferryman-selected Fate/Doom pile would have no Boons/Hexes
            # to draw from.
            if card.is_fate or card.is_doom:
                continue
            if card.starting_supply(self) <= 0:
                continue
            if not card.may_be_bought(self):
                continue
            # Skip cards whose pile setup pulls in extra piles we can't
            # reliably initialise here (e.g. Death Cart -> Ruins, which
            # needs the engine's variant-shuffling Ruins setup).
            if card.get_additional_piles() or card.get_additional_non_supply_piles():
                continue
            candidates.append((name, card))

        if not candidates:
            return

        chosen_name, chosen_card = random.choice(candidates)
        # Register the chosen pile via the shared helper so split-pile
        # partners and any additional piles are set up the same way they
        # would be for an original-kingdom-list selection.
        self._register_kingdom_pile(chosen_card)
        self.ferryman_card_name = chosen_name
        # Build the ordered list of names in the chosen pile, so the
        # gain hook can find the current top as the pile empties.
        if isinstance(chosen_card, SplitPileMixin):
            # Top, then partner (we only pick tops, see filter above).
            self.ferryman_pile_order = [
                chosen_name, chosen_card.partner_card_name
            ]
        elif isinstance(chosen_card, AlliesSplitCard):
            self.ferryman_pile_order = list(chosen_card.pile_order)
        elif isinstance(chosen_card, WizardsSplitCard):
            self.ferryman_pile_order = list(WIZARDS_PILE_ORDER)
        else:
            self.ferryman_pile_order = [chosen_name]
        for name in self.ferryman_pile_order:
            self.original_kingdom_pile_names.add(name)
            self.non_supply_pile_names.add(name)
        if self.black_market_deck:
            reserved = set(self.ferryman_pile_order)
            self.black_market_deck = [
                name for name in self.black_market_deck if name not in reserved
            ]

    def _is_ferryman_reserved_pile_name(self, name: str) -> bool:
        """Whether ``name`` is in the pile set aside by Ferryman.

        The pile lives in ``self.supply`` for count tracking, but by rule it
        is not part of the Supply and can only be gained by gaining Ferryman.
        """

        return bool(
            name
            and (
                name in self.ferryman_pile_order
                or (
                    not self.ferryman_pile_order
                    and name == self.ferryman_card_name
                )
            )
        )

    def _setup_dark_ages_piles(self, kingdom_cards: list[Card]) -> None:
        """Build the shuffled Ruins / Knights piles and Madman / Mercenary piles."""
        from dominion.cards.dark_ages.ruins import RUIN_VARIANT_NAMES
        from dominion.cards.dark_ages.knights import KNIGHT_NAMES

        if "Ruins" in self.supply:
            n_players = max(2, len(self.players))
            ruins_count = 10 * (n_players - 1)
            ruin_pool: list[str] = []
            per_variant = (ruins_count // len(RUIN_VARIANT_NAMES)) + 1
            for variant in RUIN_VARIANT_NAMES:
                ruin_pool.extend([variant] * per_variant)
            random.shuffle(ruin_pool)
            ruin_pool = ruin_pool[:ruins_count]
            random.shuffle(ruin_pool)
            self.pile_order["Ruins"] = ruin_pool
            self.supply["Ruins"] = len(ruin_pool)

        if "Knights" in self.supply:
            order = list(KNIGHT_NAMES)
            random.shuffle(order)
            self.pile_order["Knights"] = order
            self.supply["Knights"] = len(order)

        # Madman (Hermit) and Mercenary (Urchin) piles are registered via
        # ``get_additional_non_supply_piles`` on those cards, so they land
        # in ``non_supply_pile_names`` and never count toward the
        # three-empty-piles game end.

        # Latch the Charlatan game-level rule at setup time. If Charlatan is
        # part of this game (Supply or Black Market deck), the "Curses are
        # Treasures worth $1" effect applies for the entire game — even if
        # the Charlatan pile is later removed by something like Divine Wind
        # before the first Curse-as-Treasure check could observe it live.
        if "Charlatan" in self.supply or "Charlatan" in self.black_market_deck:
            self._charlatan_seen = True

        # Same latch for Shaman's game-wide start-of-turn rule. Shaman is
        # "in the game" for the whole game once it is in the Supply or the
        # Black Market deck at setup; buying the only copy out of the Black
        # Market deck must not switch the rule off.
        if "Shaman" in self.supply or "Shaman" in self.black_market_deck:
            self._shaman_seen = True

    def gain_ruins(self, target) -> Card | None:
        """Resolve a "gain a Ruins" by handing over the top of the Ruins pile."""
        order = self.pile_order.get("Ruins")
        if not order:
            if self.supply.get("Ruins", 0) > 0:
                self.supply["Ruins"] -= 1
                return self.gain_card(target, get_card("Ruins"))
            return None

        if not order:
            return None
        top_name = order.pop()
        self.supply["Ruins"] = max(0, self.supply.get("Ruins", 0) - 1)
        return self.gain_card(target, get_card(top_name))

    def top_of_pile(self, pile_name: str) -> Card | None:
        """Return a card object representing the top of an ordered pile, or None."""
        order = self.pile_order.get(pile_name)
        if not order:
            return None
        return get_card(order[-1])

    def _iter_gainable_supply_cards(self):
        """Yield normal Supply piles that card effects may gain from."""

        for name, count in self.supply.items():
            if count <= 0:
                continue
            if name in self.non_supply_pile_names:
                continue
            if (
                self._is_ferryman_reserved_pile_name(name)
                and not getattr(self, "_allow_ferryman_pile_gain", False)
            ):
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if not card.may_be_gained(self):
                continue
            yield name, card, count

    def _prepare_black_market_deck(self, kingdom_cards: list[Card]) -> None:
        """Build and shuffle the Black Market deck for this game."""

        supply_names = set(self.supply.keys())
        deck: list[str] = []
        for name in get_all_card_names():
            if name in supply_names:
                continue
            try:
                card = get_card(name)
            except ValueError:
                continue
            if getattr(card, "is_event", False) or getattr(card, "is_project", False):
                continue
            if card.name in {"Copper", "Silver", "Gold", "Estate", "Duchy", "Province", "Curse", "Platinum", "Colony"}:
                continue
            if CardType.LOOT in card.types or card.name in {"Horse", "Spoils", "Ruins"}:
                continue
            deck.append(card.name)
        random.shuffle(deck)
        self.black_market_deck = deck

        self.log_callback(f"Supply initialized: {self.supply}")

    @property
    def empty_piles(self) -> int:
        """Return number of empty supply piles, counting split/Wizards/Castles piles once."""
        from dominion.cards.allies.wizards import WIZARDS_PILE_ORDER, WizardsSplitCard
        from dominion.cards.allies._split_base import AlliesSplitCard
        from dominion.cards.empires.castles import CASTLE_ORDER

        castle_names = set(CASTLE_ORDER)

        counted: set[str] = set()
        empties = 0
        for name in list(self.supply.keys()):
            if name in counted:
                continue
            # Non-Supply piles (e.g. Tournament Prizes) live in self.supply
            # for lookup convenience but must not advance the three-empty-
            # piles end condition.
            if name in self.non_supply_pile_names:
                counted.add(name)
                continue
            # Empires Castles: all 8 distinct Castle cards form one supply pile
            # for game-end purposes. Counting them individually would let
            # emptying three Castle ranks trip the "three piles depleted"
            # condition even when Castles as a whole still has cards.
            if name in castle_names:
                counted.update(castle_names)
                if all(
                    self.supply.get(n, 0) == 0
                    for n in castle_names
                    if n in self.supply
                ):
                    empties += 1
                continue
            card = get_card(name)
            if isinstance(card, WizardsSplitCard):
                wizard_names = set(WIZARDS_PILE_ORDER)
                counted.update(wizard_names)
                if all(self.supply.get(n, 0) == 0 for n in wizard_names if n in self.supply):
                    empties += 1
            elif isinstance(card, AlliesSplitCard):
                pile_names = set(card.pile_order)
                counted.update(pile_names)
                if all(self.supply.get(n, 0) == 0 for n in pile_names if n in self.supply):
                    empties += 1
            elif isinstance(card, SplitPileMixin):
                partner = card.partner_card_name
                counted.add(name)
                counted.add(partner)
                if self.supply.get(name, 0) == 0 and self.supply.get(partner, 0) == 0:
                    empties += 1
            else:
                counted.add(name)
                if self.supply.get(name, 0) == 0:
                    empties += 1
        return empties

    def handle_start_phase(self):
        """Handle the start of turn phase."""
        player = self.current_player
        if getattr(player, "turns_to_skip", 0):
            player.turns_to_skip -= 1
            # Allies FAQ: skipped turns count for the tiebreak as if taken.
            player.turns_taken += 1
            player.voyage_extra_turn_pending = False
            player.mission_extra_turn_pending = False
            player.mission_no_buy_turn = False
            player.journey_extra_turn_pending = False
            player.outpost_pending = False
            player.voyage_cards_from_hand_remaining = None
            player.outpost_taken_last_turn = False
            player.took_extra_turn_last_turn = False
            if self.fleet_extra_round_active:
                if self.fleet_extra_players and self.fleet_extra_players[0] is player:
                    self.fleet_extra_players.pop(0)
                if self.fleet_extra_players:
                    self.current_player_index = self.players.index(self.fleet_extra_players[0])
            else:
                self.current_player_index = (self.current_player_index + 1) % len(self.players)
                if self.current_player_index == 0:
                    self.turn_number += 1
            self.extra_turn = False
            return
        self._start_duration_snapshot = (list(player.duration), list(player.multiplied_durations))
        quartermaster_instructions = [
            card for zone in self._start_duration_snapshot for card in zone
            if card.name == "Quartermaster"
        ]
        # Menagerie "next turn" Ways: take what was banked by LAST turn's
        # plays before any start-of-turn play (Ghost, Clerk, Hasty, Patient,
        # Turtle itself) can bank new values; anything scheduled during this
        # start phase belongs to the following turn.
        squirrel_pending = getattr(player, "squirrel_pending", 0)
        player.squirrel_pending = 0
        turtle_set_aside = list(getattr(player, "turtle_set_aside", None) or [])
        player.turtle_set_aside = []
        player.turns_taken += 1

        # Reset per-turn flags
        player.ignore_action_bonuses = False
        player.collection_played = 0
        player.goons_played = 0
        player.merchant_guilds_played = 0
        player.cost_reduction = 0
        player.innovation_used = False
        player.citadel_used = False
        player.groundskeeper_bonus = 0
        player.crossroads_played = 0
        player.fools_gold_played = 0
        player.walled_villages_played = 0
        player.actions_gained_this_turn = 0
        player.cauldron_triggered = False
        player.cards_gained_this_turn = 0
        player.gained_victory_this_buy_phase = False
        player.gained_victory_this_turn = False
        player.flagship_pending = [
            card for card in player.flagship_pending if card in player.duration
        ]
        player.highwayman_blocked_this_turn = False
        # Expire last turn's allowances before any start-of-turn gains or plays.
        player.mining_road_uses = 0
        player.actions_this_turn = 0
        player.bought_this_turn = []
        player.coins_spent_this_turn = 0
        player.banned_buys = []
        player.topdeck_gains = False
        player.way_of_seal_active = False
        player.cannot_buy_actions = False
        player.envious_effect_active = False
        player.insignia_active = False
        player.fortune_doubled_this_turn = False
        player.harbor_village_pending = 0
        player.continue_used_this_turn = False
        # Menagerie state resets
        player.cavalry_returned_this_turn = False
        player.kiln_pending = 0
        # Daimyo's "next non-Command Action this turn" replay expires when the
        # turn ends without a triggering Action being played.
        player.daimyo_pending = 0
        player.daimyo_sources = []
        player.daimyo_turn = None
        # Merchant's "first Silver this turn = +$1" tracking
        player.merchant_silver_bonus = 0
        player.merchant_silver_bonus_used = False
        # Prosperity 2E: Tiara's once-per-turn replay resets each turn
        player.tiara_replay_used = False
        # Prosperity 2E: War Chest names tracked per turn
        player.war_chest_named_this_turn = []
        # Coppersmith bonus is per-turn.
        player.coppersmiths_played = 0
        # Include trashing during the start phase in Goatherd history.
        player.cards_trashed_this_turn = 0
        # Enchantress: re-arm the "first Action this turn" override flag if a
        # caster's Enchantress is still active over this opponent.
        player.enchantress_used_this_turn = False
        # Renaissance Priest's rest-of-turn trigger resets each turn.
        player.priest_played_this_turn = 0

        # Adventures Ball: -$1 tokens queued by Ball buys on previous turns
        # apply at the start of this turn, then clear. Coins were already
        # reset to 0 by the prior turn's cleanup, so this drives them
        # negative; treasures / actions played this turn bring them back up.
        minus_coin_tokens = getattr(player, "minus_coin_tokens", 0)
        if minus_coin_tokens:
            player.coins -= minus_coin_tokens
            player.minus_coin_tokens = 0

        # Nocturne — reset per-turn counter
        player.cards_gained_this_turn_count = 0

        # Nocturne — persistent Boons given last turn fire their start-of-turn bonus.
        active_boons = list(getattr(player, "active_boons", []))
        player.active_boons = []
        for boon in active_boons:
            if boon == "The Field's Gift":
                if not player.ignore_action_bonuses:
                    player.actions += 1
                player.coins += 1
            elif boon == "The Forest's Gift":
                player.buys += 1
                player.coins += 1
            self.discard_boon(boon)

        # Nocturne — Druid's set-aside Boons fire their next-turn bonus too,
        # but they are NOT discarded; they remain set aside for the rest of
        # the game so future Druid plays still see all three.
        druid_boons = list(getattr(player, "druid_active_boons", []))
        player.druid_active_boons = []
        for boon in druid_boons:
            if boon == "The Field's Gift":
                if not player.ignore_action_bonuses:
                    player.actions += 1
                player.coins += 1
            elif boon == "The Forest's Gift":
                player.buys += 1
                player.coins += 1
            # The River's Gift +1 Card was already delivered at end of last
            # turn during cleanup. No discard — Boon stays set aside.

        # Nocturne — Lost in the Woods (Fool): may discard a card to receive a Boon
        if getattr(player, "lost_in_the_woods", False) and player.hand:
            chosen = player.ai.choose_cards_to_discard(
                self, player, list(player.hand), 1, reason="lost_in_the_woods"
            )
            if chosen:
                card = chosen[0]
                if card in player.hand:
                    player.hand.remove(card)
                    self.discard_card(player, card)
                    self.receive_boon(player)

        # Nocturne — Blessed Village pending Boons
        for _ in range(getattr(player, "pending_blessed_boons", 0)):
            self.receive_boon(player)
        player.pending_blessed_boons = 0

        # Nocturne — Ghost: play the set-aside Action twice over two turns.
        # Record the identity of every card Ghost plays this start phase so
        # the Turtle loop below can tell that Ghost, not Turtle, moved it.
        ghost_played_ids: set[int] = set()
        if getattr(player, "ghost_pending_actions", None):
            updated: list = []
            for entry in player.ghost_pending_actions:
                action_card, plays_left = entry
                if plays_left <= 0:
                    continue
                if action_card not in player.in_play:
                    player.in_play.append(action_card)
                ghost_played_ids.add(id(action_card))
                self.log_callback(
                    ("action", player.ai.name, f"Ghost replays {action_card}", {})
                )
                self.play_action_indirectly(player, action_card)
                plays_left -= 1
                if plays_left > 0:
                    updated.append((action_card, plays_left))
            player.ghost_pending_actions = updated

        # Return any cards delayed by the Delay event
        if self.current_player.delayed_cards:
            self.current_player.hand.extend(self.current_player.delayed_cards)
            self.current_player.delayed_cards = []

        # Menagerie Reap event: play any set-aside Golds from previous turn.
        reap_set_aside = getattr(self.current_player, "reap_set_aside", None)
        if reap_set_aside:
            self.current_player.reap_set_aside = []
            for gold_card in reap_set_aside:
                self.current_player.in_play.append(gold_card)
                gold_card.on_play(self)

        # Menagerie Way of the Squirrel: +2 Cards next turn (banked draw).
        # ``squirrel_pending`` was snapshotted at the top of this method.
        if squirrel_pending > 0:
            self.draw_cards(self.current_player, squirrel_pending)

        # Menagerie Way of the Turtle: play the cards set aside last turn.
        # ``turtle_set_aside`` was snapshotted at the top of this method.
        # Each is a real play, so it goes through the shared indirect-play
        # helper (own Way offer, prophecy/ally/tavern hooks, Citadel replay,
        # action counters). A Turtle-played card may choose Turtle again; it
        # then lands in the fresh list for the following turn.
        for c in turtle_set_aside:
            # The same instance can be pending for both Ghost and Turtle (a
            # Ghost replay that chose Turtle). Ghost above already took the
            # card out of the set-aside zone and played it, so Turtle's
            # "play it at the start of your next turn" cannot find the card
            # where Turtle left it: Turtle loses track of it and does
            # nothing, wherever Ghost's play sent it afterwards (still in
            # play, back on its pile via Horse or Butterfly, exiled via Worm,
            # or set aside again via Turtle). Playing it here anyway would
            # append the instance back into play alongside the copy Ghost's
            # play already returned or moved, duplicating the card.
            if id(c) in ghost_played_ids:
                continue
            if c not in self.current_player.in_play:
                self.current_player.in_play.append(c)
            self.play_action_indirectly(self.current_player, c)

        # Adventures Save: cards set aside last turn return to hand.
        if self.current_player.save_set_aside:
            self.current_player.hand.extend(self.current_player.save_set_aside)
            self.current_player.save_set_aside = []

        # Promo Summon: play any cards set aside by Summon last turn. Each
        # Action play goes through ``play_action_indirectly`` so it gets the
        # same per-play bookkeeping as the action-phase loop (Way offer,
        # actions_this_turn for Conspirator, prophecy / ally / Tavern hooks,
        # Citadel replay), matching ``_handle_hasty_start_of_turn`` /
        # ``_handle_patient_start_of_turn``.
        summoned = list(self.current_player.summon_set_aside)
        if summoned:
            self.current_player.summon_set_aside = []
            for card in summoned:
                player = self.current_player
                player.in_play.append(card)
                if self.is_action(card):
                    self.play_action_indirectly(player, card)
                else:
                    card.on_play(self)

        # Adventures: reset once-per-turn caps for events.
        self.current_player.borrow_used_this_turn = False
        self.current_player.alms_used_this_turn = False
        self.current_player.pilgrimage_used_this_turn = False
        self.current_player.travelling_fair_active = False
        # Adventures Mission: if the player bought Mission last turn, the
        # turn that's just starting IS the granted extra turn — apply the
        # "no buys" restriction now. Setting it here (rather than in
        # Mission.on_buy) ensures the player can finish buying on the turn
        # they bought Mission. The flag is cleared at the end of this extra
        # turn during cleanup (see ``handle_cleanup_phase``).
        mission_pending = getattr(
            self.current_player, "mission_extra_turn_pending", False
        )
        voyage_pending = getattr(self.current_player, "voyage_extra_turn_pending", False)
        if getattr(self.current_player, "outpost_taken_last_turn", False):
            self.current_player.mission_extra_turn_pending = False
            self.current_player.voyage_extra_turn_pending = False
        elif voyage_pending:
            self.current_player.voyage_cards_from_hand_remaining = 3
            self.current_player.voyage_extra_turn_pending = False
            self.current_player.mission_extra_turn_pending = False
        elif mission_pending:
            self.current_player.mission_no_buy_turn = True
            self.current_player.mission_extra_turn_pending = False
        self.current_player.mission_used_this_turn = False
        # NOTE: Haunted Woods / Swamp Hag attack counters are NOT cleared
        # here. The card text says "Until your next turn ..." — the
        # penalty must apply *during* the victim's next turn (including
        # their buy phase). The counters are cleared at end-of-turn cleanup
        # for the victim instead (see ``handle_cleanup_phase``).

        # Adventures: dispatch start-of-turn tavern triggers (Guide,
        # Ratcatcher, Transmogrify, Teacher).
        self._call_tavern_triggers(self.current_player, "start_of_turn")

        # Resolve project effects that occur at the start of the turn
        for project in self.current_player.projects:
            project.on_turn_start(self, self.current_player)

        # Renaissance: Artifact start-of-turn effects for the holder
        for artifact in self.artifacts.values():
            if artifact.holder is self.current_player:
                artifact.on_holder_turn_start(self, self.current_player)

        # Resolve Ally effects (e.g. Cave Dwellers' Favor-spending hook)
        for ally in self.allies:
            ally.on_turn_start(self, self.current_player)

        # Rising Sun: Prophecy start-of-turn hook (Kind Emperor)
        if self.prophecy is not None and self.prophecy.is_active:
            self.prophecy.on_turn_start(self, self.current_player)

        # Log turn header with complete state
        resources = {
            "actions": self.current_player.actions,
            "buys": self.current_player.buys,
            "coins": self.current_player.coins,
            "hand": [card.name for card in self.current_player.hand],
        }
        self.log_callback(
            (
                "turn_header",
                self.current_player.ai.name,
                self.current_player.turns_taken,
                resources,
            )
        )

        # Plunder Launch event: reset the once-per-turn lockout.
        self.current_player.launch_used = False
        # Plunder Journey event: reset the once-per-turn lockout.
        self.current_player.journey_used_this_turn = False

        # Only log duration phase if there are duration cards
        if self.current_player.duration:
            self.do_duration_phase()

        # Plunder Shaman setup rule: in games using Shaman, at the start of
        # every player's turn they gain a card costing up to $6 from the
        # trash. Runs after the Duration phase so cards trashed by
        # start-of-turn effects are already in the trash.
        self._handle_shaman_start_of_turn(self.current_player)

        # Plunder Deliver event: return any set-aside gains to hand.
        deliver_set_aside = getattr(self.current_player, "deliver_set_aside", None)
        if deliver_set_aside:
            self.current_player.hand.extend(deliver_set_aside)
            self.current_player.deliver_set_aside = []

        # Cornucopia & Guilds 2E Farmhands on-gain set-aside: play any cards
        # queued by gaining Farmhands last turn. This fires independently of
        # whether a Farmhands is currently in duration — the on-gain trigger
        # belongs to the gain itself, not to a played Farmhands. We resolve
        # AFTER ``do_duration_phase`` so a Duration card played from the
        # set-aside queue (e.g. Caravan, Haven) doesn't have its on_duration
        # fire on the same turn it's played.
        self._resolve_farmhands_set_aside(self.current_player)

        # Plunder Shy trait: discard Shy-pile cards in hand for +2 Cards.
        self._handle_shy_start_of_turn(self.current_player)

        # Plunder Hasty trait: play any Hasty cards set aside.
        self._handle_hasty_start_of_turn(self.current_player)

        # Plunder Patient trait: play any cards on the Patient mat.
        self._handle_patient_start_of_turn(self.current_player)

        # Plunder Quartermaster: gain or take one card for each recurring play.
        self._handle_quartermaster_start_of_turn(self.current_player, quartermaster_instructions)

        # Prosperity 2E Clerk: resolve after start-of-turn setup and draws so
        # extra-turn caps are active and newly drawn Clerks are eligible.
        self._handle_clerk_start_of_turn(self.current_player)

        self.phase = "action"

    def _handle_clerk_start_of_turn(self, player: PlayerState) -> None:
        """Play any Clerks the player wants to reveal at start of turn."""

        while True:
            clerk = next((card for card in player.hand if card.name == "Clerk"), None)
            if clerk is None:
                return

            if not player.ai.should_play_clerk_reaction(self, player, clerk):
                return

            self.log_callback(
                (
                    "action",
                    player.ai.name,
                    "plays Clerk from hand at start of turn",
                    {},
                )
            )
            if not self.play_action_from_hand_indirectly(player, clerk):
                return

    def _resolve_farmhands_set_aside(self, player: PlayerState) -> None:
        """Play any cards queued by Farmhands' on-gain trigger."""
        queue = getattr(player, "farmhands_set_aside", None)
        if not queue:
            return
        to_play = list(queue)
        player.farmhands_set_aside = []
        for card in to_play:
            player.in_play.append(card)
            if self.is_action(card):
                self.play_action_indirectly(
                    player, card, blocked_return_zone=player.discard
                )
            else:
                card.on_play(self)
                self.fire_ally_play_hooks(player, card)

    def _handle_shy_start_of_turn(self, player: PlayerState) -> None:
        shy_pile = self.trait_piles.get("Shy")
        if not shy_pile:
            return
        shy_cards = [c for c in player.hand if self.supply_pile_key(c.name) == shy_pile]
        for card in shy_cards:
            should_use = True
            if hasattr(player.ai, "should_use_shy"):
                should_use = player.ai.should_use_shy(self, player, card)
            if should_use:
                player.hand.remove(card)
                self.discard_card(player, card)
                self.draw_cards(player, 2)

    def _claim_citadel_replay(self, player: PlayerState, card: Card) -> bool:
        """Reserve Citadel's first-play trigger before any nested plays."""
        if (
            not self.is_action(card)
            or self.turn_player is not player
            or player.citadel_used
            or not any(p.name == "Citadel" for p in player.projects)
        ):
            return False
        player.citadel_used = True
        return True

    def _maybe_citadel_replay(self, player: PlayerState, card: Card, *, claimed=False) -> bool:
        """Renaissance Citadel: if this is the first Action played this turn
        and the player owns Citadel, mark the per-turn flag and replay the
        card. The replay is a play in its own right, so it is offered its
        own Way (independent of whatever the first play chose) and fires the
        per-play side effects (training token bonus, Kiln, ally play hooks)
        so it matches a regular play. Returns True if Citadel triggered.

        Callers should invoke this immediately after a successful Action
        play so it runs at most once per turn — every play site (the action
        phase loop, Way-played plays, Hasty / Patient start-of-turn, and
        Command cards like Captain that play other Actions) needs to call
        it for Citadel to behave correctly per its "first time you play an
        Action" wording.
        """
        if not claimed and not self._claim_citadel_replay(player, card):
            return False
        player.actions_this_turn += 1
        player.actions_played += 1
        self._maybe_kiln_gain(player, card)
        self._resolve_play_with_decision_context(
            player, card, lambda: self._resolve_action_text(player, card)
        )
        training_pile = getattr(player, "training_pile", None)
        if training_pile and self.supply_pile_key(card.name) == self.supply_pile_key(training_pile):
            player.coins += 1
        # Active Prophecies (Great Leader, Approaching Army, etc.)
        # react to every Action play, including this replay.
        self.fire_prophecy_action_hooks(player, card)
        self.fire_ally_play_hooks(player, card)
        # Adventures Reserves (Coin of the Realm, Royal Carriage)
        # react to action plays via Tavern triggers. Fire them on
        # the replay so the helper-driven plays match the action-
        # phase loop's behaviour.
        self._call_tavern_triggers(player, "action_played", card)
        return True

    def _handle_hasty_start_of_turn(self, player: PlayerState) -> None:
        cards = self.hasty_set_aside.pop(id(player), [])
        for card in cards:
            if self.is_action(card):
                # A real Action play: route it through the shared helper so
                # it is offered a Way and fires the per-play hooks (Citadel
                # replay included) like any other play.
                player.in_play.append(card)
                self.play_action_indirectly(player, card)
            elif self.is_treasure(card):
                player.in_play.append(card)
                card.on_play(self)
            else:
                player.discard.append(card)

    def _handle_patient_start_of_turn(self, player: PlayerState) -> None:
        cards = self.patient_mat.pop(id(player), [])
        for card in cards:
            if self.is_action(card):
                # A real Action play: route it through the shared helper so
                # it is offered a Way and fires the per-play hooks (Citadel
                # replay included) like any other play.
                player.in_play.append(card)
                self.play_action_indirectly(player, card)
            elif self.is_treasure(card):
                player.in_play.append(card)
                card.on_play(self)
            else:
                player.discard.append(card)

    def _handle_quartermaster_start_of_turn(self, player: PlayerState, instructions=None) -> None:
        """Plunder Quartermaster: each recurring play resolves one choice.

        "Choose one: gain a card costing up to $4, setting it aside on this;
        or put a card from this into your hand." Each Quartermaster keeps its
        own set-aside pile (``card.set_aside``): a copy may only take cards
        set aside on itself, so a later copy cannot take a card an earlier
        copy gained this turn. Gains route through ``gain_card`` so on-gain
        hooks fire (Watchtower, Trail, etc.); only cards that land in the
        default discard destination move onto the Quartermaster.
        """
        from ..cards.gain_decisions import gain_menu, gain_selected
        from ..cards.base_card import CardCost
        from ..ai.gain_context import FreeGainContext

        quartermasters = instructions if instructions is not None else [
            c for c in player.duration + player.multiplied_durations if c.name == "Quartermaster"
        ]
        if not quartermasters:
            return
        for qm in quartermasters:
            mat = qm.set_aside
            candidates = gain_menu(self, player, CardCost(coins=4))
            option = player.ai.choose_quartermaster_option(
                self, player, list(mat), candidates
            )
            if not isinstance(option, tuple) or len(option) != 2:
                option = ("gain", None)
            mode, pick = option
            if mode == "take":
                if pick is None or pick not in mat:
                    continue
                mat.remove(pick)
                player.hand.append(pick)
                self.log_callback(
                    ("action", player.ai.name, f"takes {pick} from Quartermaster", {})
                )
                continue
            if mode != "gain" or not candidates:
                continue
            # A strategy hook may hand back its own Card instance (or an
            # illegal one); resolve it against the offered candidates so the
            # $4 limit is enforced, falling back to the shared baseline.
            names = {c.name for c in candidates}
            if getattr(pick, "name", None) not in names:
                pick = tactical_defaults.choose_free_gain(self, player, candidates,
                    FreeGainContext.build(self, player, "Quartermaster", "quartermaster"))
            else:
                pick = next(c for c in candidates if c.name == pick.name)
            actual_gain = []
            gained = gain_selected(self, player, pick, choices=candidates,
                                   source="Quartermaster", destination="quartermaster",
                                   gain_observer=actual_gain.append)
            if gained is None:
                continue
            actual = actual_gain[0]
            moved = self._remove_gained_card_from_zones(player, actual)
            if moved:
                mat.append(actual)
            where = "onto" if moved else "via"
            self.log_callback(
                ("action", player.ai.name, f"gains {actual} {where} Quartermaster", {})
            )

    def do_duration_phase(self):
        """Resolve pending instructions; completed cards stay until cleanup."""
        player = self.current_player
        snapshot = getattr(self, "_start_duration_snapshot", None)
        if snapshot is None:
            snapshot = (list(player.duration), list(player.multiplied_durations))
        self._start_duration_snapshot = None
        # Event-based Durations stay queued until their trigger. They must
        # remain visible to gains during other start-of-turn instructions.
        snapshot = tuple(
            [c for c in zone if not getattr(c, "waits_for_event", False)]
            for zone in snapshot
        )
        previous_sources = player._resolving_duration_sources
        player._resolving_duration_sources = list(snapshot[0] + snapshot[1])
        try:
            self._resolve_duration_snapshot(player, snapshot)
        finally:
            player._resolving_duration_sources = previous_sources

    def _resolve_duration_snapshot(self, player, snapshot):
        from .inheritance import reconcile_duration_owners

        reconcile_duration_owners(player)
        origins = []
        for name, cards in zip(("duration", "multiplied_durations"), snapshot):
            for card in cards:
                owners = player.inherited_duration_plays.get((name, card), [])
                origins.append(owners.pop(0) if owners else None)
        for zone, cards in zip((player.duration, player.multiplied_durations), snapshot):
            for card in cards:
                if card in zone:
                    zone.remove(card)
        for card in dict.fromkeys(snapshot[0] + snapshot[1]):
            # The queue records pending instructions, not physical ownership.
            # A Duration trashed or otherwise moved still resolves where it is.
            if (
                not getattr(card, "virtual_supply_play", False)
                and not getattr(card, "returned_to_supply", False)
                and card not in self.trash
                and not any(card in owner.all_cards() for owner in self.players)
            ):
                player.in_play.append(card)
        rescheduled = []
        for card, origin in zip(snapshot[0] + snapshot[1], origins):
            pending_before = player.duration.count(card)
            coins_before, actions_before = player.coins, player.actions
            owner = getattr(card, "virtual_supply_owner", None)
            if origin is not None:
                before = origin.snapshot()
                previous_targets = getattr(card, "duration_targets", [])
                card.duration_targets = []
                try:
                    card.on_duration(self)
                finally:
                    origin.record(before)
                    card.duration_targets = previous_targets
            elif owner is None:
                card.on_duration(self)
            else:
                before = Counter(player.duration + player.multiplied_durations)
                try:
                    card.on_duration(self)
                finally:
                    self._attach_supply_duration_targets(player, owner, card, before)
            self.log_callback(
                (
                    "action",
                    player.ai.name,
                    f"resolves duration effect of {card}",
                    {
                        "coins_before": coins_before,
                        "coins_after": player.coins,
                        "actions_before": actions_before,
                        "actions_after": player.actions,
                    },
                )
            )
            if (
                getattr(card, "duration_persistent", False)
                and not getattr(card, "schedules_own_duration", False)
                and player.duration.count(card) == pending_before
            ):
                # Retain one entry per recurring play, including instructions
                # whose physical card has left play. Some legacy cards enqueue
                # themselves, in which case this invocation already has an entry.
                player.duration.append(card)
                if origin is not None:
                    player.inherited_duration_plays.setdefault(("duration", card), []).append(origin)
                rescheduled.append(card)
        # Shared set-aside storage (such as a repeated Archive) can be exhausted
        # by a later invocation in this same batch. Release earlier renewals too.
        for card in rescheduled:
            if not getattr(card, "duration_persistent", False) and card in player.duration:
                player.duration.remove(card)
                owners = player.inherited_duration_plays.get(("duration", card), [])
                if owners:
                    owners.pop(0)

    def handle_action_phase(self):
        """Handle the action phase of a turn."""
        player = self.current_player
        enlightened = (
            self.prophecy is not None
            and self.prophecy.is_active
            and self.prophecy.name == "Enlightenment"
        )

        steps = 0
        while True:
            steps += 1
            if steps > PHASE_STEP_LIMIT:
                raise PhaseStepLimitExceeded(
                    f"action phase exceeded {PHASE_STEP_LIMIT} plays in a single turn "
                    f"(player={getattr(player.ai, 'name', '?')}, "
                    f"turn={self.turn_number}, hand_size={len(player.hand)}, "
                    f"actions_left={player.actions})"
                )
            action_cards = [
                card for card in player.hand
                if self.is_action(card) and self._voyage_can_play_from_hand(player)
            ]
            # Rising Sun: Enlightenment turns Treasures into Actions for all
            # purposes — they can be played from your hand in the Action phase.
            if enlightened:
                action_cards += [
                    card for card in player.hand
                    if (
                        self.is_treasure(card)
                        and not self.is_action(card)
                        and self._voyage_can_play_from_hand(player)
                    )
                ]
            # Rising Sun: Shadow cards may be played from the deck whenever
            # you could normally play an Action.
            shadow_in_deck = [card for card in player.deck if card.is_shadow]
            playable = [
                card for card in action_cards
                if not self._warlord_blocks_action_play(player, card)
            ] + shadow_in_deck

            if not playable:
                break

            if player.actions == 0:
                if player.villagers > 0:
                    player.villagers -= 1
                    player.actions += 1
                    self.log_callback(
                        (
                            "action",
                            player.ai.name,
                            "spends a Villager for +1 Action",
                            {"villagers_remaining": player.villagers},
                        )
                    )
                else:
                    break

            was_choosing_main_action = getattr(self, "_choosing_main_action_phase", False)
            self._choosing_main_action_phase = True
            try:
                choice = player.ai.choose_action(self, playable + [None])
            finally:
                self._choosing_main_action_phase = was_choosing_main_action
            if choice is None:
                break

            way = None
            if self.ways:
                way = player.ai.choose_way(self, choice, self.ways + [None])

            # Update metrics for actions played
            if self.logger:
                self.logger.current_metrics.actions_played[player.ai.name] = (
                    self.logger.current_metrics.actions_played.get(player.ai.name, 0) + 1
                )
                self.logger.current_metrics.cards_played[choice.name] = (
                    self.logger.current_metrics.cards_played.get(choice.name, 0) + 1
                )

            # Log action play with context
            context = {
                "remaining_actions": player.actions - 1,
                "hand": [c.name for c in player.hand if c != choice],
            }
            landings = self._begin_card_play(player, choice)
            action_desc = f"plays {choice}"
            replay_owners = self._claim_noncommand_replays(player, choice)
            replay_before = Counter(player.duration + player.multiplied_durations)
            if way:
                action_desc += f" using {way.name}"
            self.log_callback(("action", player.ai.name, action_desc, context))

            player.actions -= 1
            player.actions_played += 1
            player.actions_this_turn += 1
            # Shadow cards are played from the deck; everything else from hand.
            if choice in player.hand:
                self.move_card_from_hand_to_play(player, choice)
            elif choice in player.deck:
                player.deck.remove(choice)
                player.in_play.append(choice)
            # Track coins before play for Harbor Village bonus
            coins_before_action = player.coins
            harbor_pending = getattr(player, "harbor_village_pending", 0)
            player.harbor_village_pending = 0

            # Training token: +$1 when playing a card from the trained pile
            training_pile = getattr(player, "training_pile", None)

            if way:
                citadel_replay = self._claim_citadel_replay(player, choice)
                # Same Way protocol as the shared helper: proxy flag for
                # Chameleon/Mouse, then the pile-token/Champion bonuses and
                # Urchin reaction for the card actually played.
                self._maybe_kiln_gain(player, choice)
                self._resolve_play_with_decision_context(
                    player, choice, lambda: self._apply_way_text(player, choice, way),
                    harbor_pending=harbor_pending, coins_before=coins_before_action,
                    harbor_after_followups=True,
                )
                if training_pile and self.supply_pile_key(choice.name) == self.supply_pile_key(training_pile):
                    player.coins += 1
                self._finish_landing_parties(player, landings)
                # Allies that react to plays still fire when an Action is
                # played using a Way: the card itself was played, just with
                # different text. Match the non-Way branch's behaviour.
                self.fire_ally_play_hooks(player, choice)
                # Renaissance Citadel: a Way-played Action still counts as
                # the first Action played this turn — replay it. The replay
                # is its own play and gets its own Way offer.
                self._maybe_citadel_replay(player, choice, claimed=citadel_replay)
                self._replay_claimed_actions(player, choice, replay_owners)
            else:
                # Plunder Reckless trait: cards from the Reckless pile play twice.
                reckless_extra = 1 if self.pile_trait(choice.name) == "Reckless" else 0

                # Plunder Rush event: next Action plays twice.
                rush_extra = 0
                rush_count = self.rush_pending.get(id(player), 0)
                if rush_count > 0:
                    rush_extra = 1
                    self.rush_pending[id(player)] = rush_count - 1

                # Renaissance Citadel: first Action played each turn is
                # replayed afterwards. Implemented as an extra iteration of
                # the play loop (matches Daimyo / Reckless / Rush). Live
                # Action types include enlightened Treasures; inherited
                # Estates also count as Action plays here.
                citadel_extra = 0
                if (
                    self.is_action(choice)
                    and not player.citadel_used
                    and any(p.name == "Citadel" for p in player.projects)
                ):
                    player.citadel_used = True
                    citadel_extra = 1

                plays = (
                    1
                    + len(replay_owners)
                    + reckless_extra
                    + rush_extra
                    + citadel_extra
                )
                play_indices = list(range(plays))
                for play_index in play_indices:
                    if play_index:
                        fresh = self._claim_noncommand_replays(player, choice)
                        play_indices.extend(range(len(play_indices), len(play_indices) + len(fresh)))
                        replay_owners.extend(fresh)
                        player.actions_this_turn += 1
                        player.actions_played += 1
                    self._maybe_kiln_gain(player, choice)
                    if enlightened and self.is_treasure(choice):
                        # Treasure played in Action phase under Enlightenment:
                        # +1 Card, +1 Action (instead of its normal text).
                        self.draw_cards(player, 1)
                        if not player.ignore_action_bonuses:
                            player.actions += 1
                        self._apply_external_play_bonuses(player, choice)
                        self._fire_urchin_reaction(player, choice)
                    elif (
                        self.is_action(choice)
                        and getattr(player, "enchantress_active", False)
                        and not getattr(player, "enchantress_used_this_turn", False)
                    ):
                        # Empires Enchantress: opponent's first Action this
                        # turn under Enchantress's duration is replaced with
                        # "+1 Card, +1 Action". The ``enchantress_active``
                        # flag stays set until the caster's next turn so
                        # extra turns (e.g. Outpost) before then are still
                        # affected; ``enchantress_used_this_turn`` is reset
                        # at each turn start to re-arm the override.
                        player.enchantress_used_this_turn = True
                        self.draw_cards(player, 1)
                        player.actions += 1
                        self.log_callback(
                            (
                                "action",
                                player.ai.name,
                                f"is enchanted while playing {choice} (gets +1 Card +1 Action instead)",
                                {},
                            )
                        )
                        # Per Enchantress's wording, the card is still PLAYED
                        # (only its effect is replaced). If it is an Attack,
                        # any Urchin in play still reacts. Card.on_play was
                        # not invoked, so fire the reaction explicitly here.
                        self._fire_urchin_reaction(player, choice)
                    else:
                        self._resolve_play_with_decision_context(
                            player, choice, lambda: choice.on_play(self),
                            harbor_pending=harbor_pending, coins_before=coins_before_action,
                            harbor_after_followups=True,
                        )
                    if training_pile and self.supply_pile_key(choice.name) == self.supply_pile_key(training_pile):
                        player.coins += 1

                    if landings:
                        self._finish_landing_parties(player, landings)
                        landings = ()
                    # NOTE: Adventures pile-token bonuses (+1 Card / +1 Action
                    # / +1 Buy / +$1) and Champion's "+1 Action per Action
                    # play" are now applied inside ``Card.on_play`` so they
                    # fire on EVERY play of the card (Throne Room, King's
                    # Court, Procession, Crown, Captain, Imp, Conclave,
                    # Vassal, Band of Misfits, etc.) — not just here in the
                    # main action-phase loop.

                    # Rising Sun: Prophecy hooks fire after each play
                    if self.prophecy is not None and self.prophecy.is_active:
                        self.prophecy.on_play_action(self, player, choice)
                        if choice.is_attack:
                            self.prophecy.on_play_attack(self, player, choice)

                    # Note: Urchin's react_to_attack_played is fired from
                    # Card.on_play, so it correctly catches Attacks played
                    # indirectly via Throne Room, King's Court, Procession,
                    # or Band of Misfits as well. The Enchantress branch
                    # above does not call on_play, so it triggers Urchin's
                    # reaction explicitly via _fire_urchin_reaction.

                    # Allies hook: any Ally that reacts to plays
                    # (Circle of Witches, League of Shopkeepers,
                    # Fellowship of Scribes).
                    self.fire_ally_play_hooks(player, choice)

                    # Adventures: Tavern triggers — Coin of the Realm and
                    # Royal Carriage may call themselves after an Action play.
                    self._call_tavern_triggers(player, "action_played", choice)

                self._retain_replay_owners(player, replay_owners, choice, replay_before)

            # Harbor Village bonus: +$1 if the action gave +$
            if harbor_pending > 0:
                coins_gained = player.coins - coins_before_action
                if coins_gained > 0:
                    player.coins += harbor_pending

            # Plunder Inspiring trait: after playing, may play an Action you
            # don't already have a copy of in play.
            self._maybe_inspiring_extra_play(player, choice)

        self.phase = "treasure"

    def _fire_urchin_reaction(self, player: PlayerState, attack_card: Card) -> None:
        """Trigger Urchin's react_to_attack_played for any Urchins this player
        has in play, when an Attack card is played but Card.on_play did not
        run (e.g. Enchantress substitutes its effect). Mirrors the trigger in
        Card.on_play so both code paths agree.
        """
        if not attack_card.is_attack or attack_card.name == "Urchin":
            return
        urchins = [
            c for c in list(player.in_play)
            if c.name == "Urchin" and c is not attack_card
        ]
        for urchin in urchins:
            react = getattr(urchin, "react_to_attack_played", None)
            if react is None:
                continue
            try:
                react(self, player, attack_card)
            except AttributeError:
                pass

    def _maybe_inspiring_extra_play(self, player: PlayerState, just_played: Card) -> None:
        if self.pile_trait(just_played.name) != "Inspiring":
            return
        in_play_names = {c.name for c in player.in_play}
        candidates = [
            c for c in player.hand
            if (
                self.is_action(c)
                and c.name not in in_play_names
                and not self._warlord_blocks_action_play(player, c)
                and self._voyage_can_play_from_hand(player)
            )
        ]
        if not candidates:
            return
        choice = player.ai.choose_action(self, candidates + [None])
        if choice not in candidates:
            return
        if not self.move_card_from_hand_to_play(player, choice):
            return
        if self.play_action_indirectly(player, choice, blocked_return_zone=player.hand):
            self._maybe_inspiring_extra_play(player, choice)

    def charlatan_curse_active(self) -> bool:
        """Whether Charlatan's "Curses are Treasures worth $1" rule is active.

        Per Prosperity 2E this applies "for the entire game and in all
        situations" once Charlatan is part of the game. The authoritative
        source is a setup-time latch (``_charlatan_seen``) set in
        ``setup_supply`` when Charlatan is in the Supply or the Black
        Market deck. Once latched, the flag stays True for the remainder
        of the game even if the Charlatan pile is later removed (e.g. by
        Divine Wind) or bought out of the Black Market deck.

        Live ``supply`` / ``black_market_deck`` checks act only as a
        defensive backstop for code paths that may have skipped setup;
        they never consult player zones or the trash, so stale state from
        a prior game on a reused ``GameState`` cannot reactivate the
        rule.
        """
        if getattr(self, "_charlatan_seen", False):
            return True
        if "Charlatan" in self.supply:
            self._charlatan_seen = True
            return True
        if "Charlatan" in self.black_market_deck:
            self._charlatan_seen = True
            return True
        return False

    def live_type_count(self, card: Card, player: PlayerState | None = None) -> int:
        """Distinct current types, including globally active Inheritance.

        Includes global modifiers such as Charlatan, Capitalism and Enlightenment.
        """
        from ..cards.base_card import CardType

        types = set(card.types)
        if self.is_action(card):
            types.add(CardType.ACTION)
        if self.is_treasure(card):
            types.add(CardType.TREASURE)
        if self.players and self.is_inherited_estate(self.turn_player, card):
            # Current Inheritance adds Action and Command, not the types of
            # the set-aside Action (or that Action's Capitalism qualification).
            types.update((CardType.ACTION, CardType.COMMAND))
        return len(types)

    def is_inherited_estate(self, player: PlayerState, card: Card) -> bool:
        """Whether Inheritance changes Estates everywhere on the actual turn.

        ``player`` is retained for callers that build an owned-card menu; the
        modifier is determined by the turn owner, even during a reaction play.
        """
        return (
            card.name == "Estate"
            and bool(self.players)
            and bool(self.turn_player.inherited_action_name)
        )

    def is_action(self, card: Card) -> bool:
        """Action type including Treasures made Actions by Enlightenment."""
        return card.is_action or (
            bool(self.players) and self.is_inherited_estate(self.turn_player, card)
        ) or (
            self.prophecy is not None
            and self.prophecy.is_active
            and self.prophecy.name == "Enlightenment"
            and self.is_treasure(card)
        )

    def is_command(self, card: Card) -> bool:
        return card.is_command or (
            bool(self.players) and self.is_inherited_estate(self.turn_player, card)
        )

    def is_treasure(self, card: Card) -> bool:
        """Treasure check that respects game-level type modifiers.

        While ``card.is_treasure`` is a static type query, the live game
        may add the Treasure type to a card (Charlatan for Curse, Capitalism
        for coin-producing Actions during its owner's turn). Use this when asking
        "is this a Treasure right now?".
        """
        if card.is_treasure:
            return True
        if card.name == "Curse" and self.charlatan_curse_active():
            return True
        turn_player = self.turn_player if self.players else None
        if card.is_action and card.name in ACTIONS_WITH_PRINTED_COINS and turn_player is not None:
            return any(p.name == "Capitalism" for p in turn_player.projects)
        return False

    def _handle_start_of_buy_phase_effects(self) -> None:
        """Apply state effects that trigger at the start of the buy phase."""

        player = self.current_player
        player.cannot_buy_actions = False
        player.envious_effect_active = False
        player.cards_gained_this_buy_phase = 0
        player.gained_victory_this_buy_phase = False

        # Renaissance: Artifact start-of-buy-phase effects (Treasure Chest)
        for artifact in self.artifacts.values():
            if artifact.holder is player:
                artifact.on_holder_buy_phase_start(self, player)

        # Renaissance: project end-of-buy-phase markers reset for Pageant /
        # Exploration tracking.
        player.gained_action_or_treasure_this_buy_phase = False

        if player.deluded:
            player.deluded = False
            player.cannot_buy_actions = True

        if player.envious:
            player.envious = False
            player.envious_effect_active = True

        # Empires Landmarks: Arena's start-of-buy discard-for-VP option.
        for landmark in self.landmarks:
            landmark.on_buy_phase_start(self, player)

        # Rising Sun Flourishing Trade: leftover Action plays become Buys.
        if (
            self.prophecy is not None
            and self.prophecy.is_active
            and self.prophecy.name == "Flourishing Trade"
            and player.actions > 0
        ):
            converted = player.actions
            player.actions = 0
            player.buys += converted

        # Allies: hook called at start of buy phase
        # (Market Towns, Peaceful Cult).
        for ally in self.allies:
            hook = getattr(ally, "on_buy_phase_start", None)
            if hook is not None:
                hook(self, player)

    def _highwayman_blocks_treasure(self, player: PlayerState, card: Card) -> bool:
        """Consume the owner's first-Treasure block unless Enlightenment replaces it."""
        enlightened_action_phase = (
            self.phase == "action"
            and self.prophecy is not None
            and self.prophecy.is_active
            and self.prophecy.name == "Enlightenment"
        )
        if (
            self.turn_player is player
            and self.is_treasure(card)
            and not enlightened_action_phase
            and getattr(player, "highwayman_attacks", 0) > 0
            and not getattr(player, "highwayman_blocked_this_turn", False)
        ):
            player.highwayman_blocked_this_turn = True
            return True
        return False

    def play_treasure_indirectly(self, player: PlayerState, choice: Card) -> int:
        """Resolve a Treasure already in play, including attacks and play hooks.

        The caller establishes the player's execution context and moves the
        card into play. This does not enter the Buy phase or spend an Action.
        Return the coin total used by the normal Treasure-phase play log.
        """
        # Update metrics for treasures played
        if self.logger:
            self.logger.current_metrics.cards_played[choice.name] = (
                self.logger.current_metrics.cards_played.get(choice.name, 0) + 1
            )

        landings = self._begin_card_play(player, choice)
        replay_owners = self._claim_noncommand_replays(player, choice)
        self._maybe_kiln_gain(player, choice)
        coins_before = player.coins
        blocked = self._highwayman_blocks_treasure(player, choice)

        def play_instructions(suppressed=False):
            if self.is_action(choice):
                self.play_action_indirectly(
                    player,
                    choice,
                    apply_enchantress=self.turn_player is player,
                    suppress_instructions=suppressed,
                    shared_play_hooks=False,
                )
            elif not suppressed:
                choice.on_play(self)
            else:
                self._apply_external_play_bonuses(player, choice)
                self._fire_urchin_reaction(player, choice)

        play_instructions(suppressed=blocked)
        self._finish_landing_parties(player, landings)
        # Resolve this play's Ally hook before a replay can change Favors.
        self.fire_ally_play_hooks(player, choice)
        # Plunder Reckless trait: Treasures from Reckless pile play twice.
        if self.pile_trait(choice.name) == "Reckless":
            if choice in player.in_play:
                play_instructions()
                if self.prophecy is not None and self.prophecy.is_active:
                    self.prophecy.on_play_treasure(self, player, choice)
                self.fire_ally_play_hooks(player, choice)
        if self.turn_player is player:
            self._maybe_corsair_trash(player, choice)
        coins_after = player.coins
        if (
            player.envious_effect_active
            and choice.name in {"Silver", "Gold"}
            and coins_after > coins_before + 1
        ):
            player.coins = coins_before + 1
            coins_after = player.coins

        # Rising Sun: Prophecy hooks fire after each treasure plays
        if self.prophecy is not None and self.prophecy.is_active:
            self.prophecy.on_play_treasure(self, player, choice)

        # Renaissance Citadel: if Capitalism makes an Action card
        # playable in the Buy/Treasure phase, that play still
        # counts as the first Action played this turn and Citadel
        # replays it. The helper's is_action gate filters regular
        # Treasures out automatically.
        self._maybe_citadel_replay(player, choice)

        # Prosperity 2E: Tiara — once per turn, when you play a
        # Treasure, you may play it again. Tiara may target itself
        # (the once-per-turn limit is enforced by ``tiara_replay_used``).
        if (
            not getattr(player, "tiara_replay_used", False)
            and any(card.name == "Tiara" for card in player.in_play)
            and choice in player.in_play
        ):
            if player.ai.should_replay_treasure_with_tiara(
                self, player, choice
            ):
                player.tiara_replay_used = True
                play_instructions()
                if self.prophecy is not None and self.prophecy.is_active:
                    self.prophecy.on_play_treasure(self, player, choice)
                # Tiara's bonus replay is another play of the
                # treasure, so Allies that react to plays should
                # fire again here.
                self.fire_ally_play_hooks(player, choice)

        # Plunder Inspiring trait: applies to any pile, including
        # Treasures. After playing this Treasure, the player may play
        # an Action from hand they don't already have in play.
        self._maybe_inspiring_extra_play(player, choice)

        self._replay_claimed_actions(player, choice, replay_owners, treasure=True)
        return player.coins

    def handle_treasure_phase(self):
        """Handle the treasure phase of a turn."""
        player = self.current_player

        self._handle_start_of_buy_phase_effects()

        steps = 0
        while True:
            steps += 1
            if steps > PHASE_STEP_LIMIT:
                raise PhaseStepLimitExceeded(
                    f"treasure phase exceeded {PHASE_STEP_LIMIT} plays in a single turn "
                    f"(player={getattr(player.ai, 'name', '?')}, turn={self.turn_number})"
                )
            # ``is_treasure`` respects game-level type modifiers — notably
            # Charlatan, which makes Curses Treasures for the whole game.
            if self._voyage_can_play_from_hand(player):
                treasures = [card for card in player.hand if self.is_treasure(card)]
            else:
                treasures = []
            if not treasures:
                break

            choice = player.ai.choose_treasure(self, treasures + [None])
            if choice is None:
                break

            coins_before = player.coins
            if not self.move_card_from_hand_to_play(player, choice):
                break

            coins_after = self.play_treasure_indirectly(player, choice)

            remaining = [c.name for c in player.hand if self.is_treasure(c)]
            context = {
                "coins_before": coins_before,
                "coins_added": coins_after - coins_before,
                "coins_after": coins_after,
                "remaining_treasures": remaining,
            }
            self.log_callback(("action", player.ai.name, f"plays {choice}", context))

            # Villa gained by Anvil (or another Treasure) returns to Actions
            # after the current Treasure has finished resolving.
            if self.phase == "action":
                return

        self.phase = "buy"

    def handle_buy_phase(self):
        """Handle the buy phase of a turn."""
        player = self.current_player

        steps = 0
        while True:
            steps += 1
            if steps > PHASE_STEP_LIMIT:
                raise PhaseStepLimitExceeded(
                    f"buy phase exceeded {PHASE_STEP_LIMIT} iterations in a single turn "
                    f"(player={getattr(player.ai, 'name', '?')}, turn={self.turn_number}, "
                    f"buys_left={player.buys}, coins={player.coins})"
                )
            if player.debt > 0:
                if player.coins + player.coin_tokens > 0:
                    paid = min(player.debt, player.coins + player.coin_tokens)
                    coins_paid = min(max(0, player.coins), paid)
                    maximum = paid - coins_paid
                    coffers_paid = 0
                    if maximum > 0:
                        chosen = player.ai.choose_coffers_for_debt(self, player, maximum)
                        if isinstance(chosen, int):
                            coffers_paid = max(0, min(chosen, maximum))
                    paid = coins_paid + coffers_paid
                    if paid == 0:
                        break
                    player.coins -= coins_paid
                    player.coin_tokens -= coffers_paid
                    player.coins_spent_this_turn += paid
                    player.debt -= paid
                    context = {
                        "paid_debt": paid,
                        "remaining_debt": player.debt,
                        "remaining_coins": player.coins,
                    }
                    self.log_callback(
                        ("action", player.ai.name, f"pays {paid} Debt", context)
                    )
                    if player.debt > 0:
                        # A partial payment ends this decision; do not ask
                        # repeatedly and drain Coffers the AI chose to keep.
                        break
                    continue
                break

            if player.buys <= 0:
                break

            affordable = [c for c in self._get_affordable_cards(player) if c is not None]

            if not affordable:
                break

            # A purchase restriction must not remove the card from the Supply
            # or block effects that use choose_buy to resolve a free gain.
            excluded = getattr(player.ai, "excluded_purchase", None)
            if excluded:
                affordable = [card for card in affordable if card.name != excluded]
            choice = self._choose_safe_buy(player, affordable)
            if choice is None:
                break

            if excluded and choice.name == excluded:
                raise AssertionError("AI returned an excluded purchase")
            self._commit_buy(player, choice)
            if (audit := getattr(player.ai, "purchase_audit", None)) is not None:
                audit.append(choice.name)

            # Cavalry: "if it's your Buy phase, return to your Action phase."
            # Play the new Action phase (with whatever Actions remain), then a
            # fresh Treasure/Buy phase — start-of-Buy effects fire again —
            # and keep buying with the coins already accumulated.
            while self.phase == "action":
                self.handle_action_phase()
                self.handle_treasure_phase()

        self._handle_buy_phase_end(player)
        self.phase = "night"

    def _commit_buy(self, player: PlayerState, card: Card) -> None:
        """Execute exactly one buy for ``player``.

        This is the shared source of truth for real buy-phase commits and
        the endgame guard's simulated buy on a cloned state.
        """
        if self.logger:
            self.logger.current_metrics.cards_bought[card.name] = (
                self.logger.current_metrics.cards_bought.get(card.name, 0) + 1
            )

        cost = self._purchase_coin_cost(player, card)
        coins_spent = min(player.coins, cost)
        tokens_spent = max(0, cost - coins_spent)
        remaining_coins = player.coins - coins_spent
        remaining_tokens = player.coin_tokens - tokens_spent
        context = {
            "cost": cost,
            "remaining_coins": remaining_coins,
            "remaining_coin_tokens": remaining_tokens,
            "remaining_buys": player.buys - 1,
        }
        self.log_callback(("action", player.ai.name, f"buys {card}", context))

        player.bought_this_turn.append(card.name)
        player.buys -= 1
        player.coins_spent_this_turn += cost

        player.potions -= card.cost.potions

        player.coins -= coins_spent
        player.coin_tokens -= tokens_spent

        overpay_amount = self._prompt_overpay(player, card)

        if getattr(card, "is_event", False):
            card.on_buy(self, player)
        elif getattr(card, "is_project", False):
            player.projects.append(card)
            card.on_buy(self, player)
        else:
            pile_name = card.name
            if card.is_knight and "Knights" in self.pile_order:
                pile_name = "Knights"
                if self.pile_order["Knights"]:
                    self.pile_order["Knights"].pop()
            self.supply[pile_name] = max(0, self.supply.get(pile_name, 0) - 1)
            self.log_callback(("supply_change", pile_name, -1, self.supply[pile_name]))
            card.on_buy(self)
            gained_card = self.gain_card(player, card)

            if overpay_amount > 0:
                card.on_overpay(self, player, overpay_amount, gained_card=gained_card)

            self._handle_on_buy_in_play_effects(player, card, gained_card)
            self._apply_embargo_tokens(player, pile_name)
            if card.is_victory:
                self._handle_hovel_reaction(player)
            self._apply_tax_tokens(player, pile_name)

            for landmark in self.landmarks:
                landmark.on_buy(self, player, card)

            if self.pile_trait(card.name) == "Nearby":
                player.buys += 1
            self._apply_adventures_attack_on_buy(player, card)
            if getattr(player, "plan_trash_piles", set()) and self.supply_pile_key(card.name) in player.plan_trash_piles and player.hand:
                trashable = list(player.hand)
                selected = player.ai.choose_card_to_trash(self, trashable + [None])
                if selected and selected in player.hand:
                    player.hand.remove(selected)
                    self.trash_card(player, selected)
            self._call_tavern_triggers(player, "buy", card)

            if player.goons_played:
                player.vp_tokens += player.goons_played

            if getattr(player, "merchant_guilds_played", 0):
                player.coin_tokens += player.merchant_guilds_played

            self._trigger_haggler_bonus(player, card)

        if card.cost.debt:
            player.debt += card.cost.debt

    def handle_night_phase(self):
        """Play Night cards from hand after Buy, before Cleanup.

        Each Night-card play follows the standard flow: ``on_play`` is called,
        the card moves to in_play, and Duration-Night cards stay in play until
        their start-of-next-turn effect resolves.
        """

        player = self.current_player
        steps = 0
        while True:
            steps += 1
            if steps > PHASE_STEP_LIMIT:
                raise PhaseStepLimitExceeded(
                    f"night phase exceeded {PHASE_STEP_LIMIT} plays in a single turn "
                    f"(player={getattr(player.ai, 'name', '?')}, turn={self.turn_number})"
                )
            if self._voyage_can_play_from_hand(player):
                night_cards = [card for card in player.hand if card.is_night]
            else:
                night_cards = []
            if not night_cards:
                break

            choice = player.ai.choose_night(self, night_cards + [None])
            if choice is None or choice not in player.hand:
                break

            self.log_callback(("action", player.ai.name, f"plays Night {choice}", {}))
            if not self.move_card_from_hand_to_play(player, choice):
                break
            choice.on_play(self)

            # Rising Sun prophecy hooks may also care about Night plays
            if self.prophecy is not None and self.prophecy.is_active:
                if self.is_action(choice):
                    self.prophecy.on_play_action(self, player, choice)
                if choice.is_attack:
                    self.prophecy.on_play_attack(self, player, choice)

            # Allies that react to plays (Circle of Witches reacting to a
            # Night Attack like Werewolf, Fellowship of Scribes reacting to
            # any played card, etc.) must also fire for Night plays.
            self.fire_ally_play_hooks(player, choice)

        self.phase = "cleanup"

    def _handle_buy_phase_end(self, player: PlayerState) -> None:
        """Resolve end-of-buy-phase triggers like Treasury and Joust."""
        # Allies: League of Bankers fires before normal end-of-buy hooks
        # so the +$ from Favors can be spent on a leftover buy if any.
        for ally in self.allies:
            hook = getattr(ally, "on_buy_phase_end", None)
            if hook is not None:
                hook(self, player)
        for card in list(player.in_play):
            if hasattr(card, "on_buy_phase_end"):
                card.on_buy_phase_end(self)
            if hasattr(card, "on_cleanup_return_province"):
                card.on_cleanup_return_province(player)

        # Empires Donate is deferred until AFTER cleanup completes, so the
        # Donate-drawn hand isn't immediately discarded by the cleanup
        # discard-and-draw cycle. ``donate_pending`` is consumed in
        # ``handle_cleanup_phase`` after the new hand has been drawn.

        # Renaissance: end-of-buy-phase project triggers (Pageant, Exploration)
        for project in player.projects:
            if hasattr(project, "on_buy_phase_end"):
                project.on_buy_phase_end(self, player)

    def _resolve_donate(self, player: PlayerState) -> None:
        """Empires Donate: dump hand+deck into discard, trash any from
        discard, then put discard into deck and shuffle."""
        import random as _random

        # Move hand and deck into discard.
        player.discard.extend(player.hand)
        player.hand = []
        player.discard.extend(player.deck)
        player.deck = []

        # AI trashes any cards from discard.
        keep = []
        to_trash = []
        for card in list(player.discard):
            choice = player.ai.choose_card_to_trash(self, [card, None])
            if choice is card:
                to_trash.append(card)
            else:
                keep.append(card)
        player.discard = keep
        for card in to_trash:
            self.trash_card(player, card)

        # Put all of discard into deck and shuffle.
        deck = list(player.discard)
        player.discard = []
        _random.shuffle(deck)
        player.deck = deck

        # Draw a fresh hand of 5.
        self.draw_cards(player, 5)

    def get_card_cost(self, player: PlayerState, card: Card) -> int:
        """Return a card's modified coin cost, or a landscape's printed cost."""
        if getattr(card, "is_event", False) or getattr(card, "is_project", False):
            return card.cost.coins

        cost = card.cost.coins - self.setup_card_cost_reduction

        if hasattr(card, "cost_modifier"):
            cost += card.cost_modifier(self, player)

        if getattr(player, "cost_reduction", 0):
            cost -= player.cost_reduction

        quarry_discount = sum(1 for c in player.in_play if c.name == "Quarry")
        if quarry_discount and self.is_action(card):
            cost -= 2 * quarry_discount

        # Rising Sun: Flourishing Trade and other cost-modifying Prophecies.
        if self.prophecy is not None and self.prophecy.is_active:
            cost += self.prophecy.cost_modifier(self, player, card)

        # Plunder Cheap trait: cards from the Cheap pile cost $1 less.
        if self.pile_trait(card.name) == "Cheap":
            cost -= 1
        # Allies "Family of Inventors": -$1 cost tokens on Supply piles.
        inventor_tokens = getattr(self, "family_inventor_tokens", {})
        if inventor_tokens:
            cost -= inventor_tokens.get(self.supply_pile_key(card.name), 0)

        # Adventures Ferry: -$2 cost token on a pile makes that pile cost $2
        # less for the token's owner.
        if self.has_pile_token(player, card.name, "-$2 cost"):
            cost -= 2

        # Adventures Bridge Troll: "While this is in play, cards cost $1 less
        # on your turn." A Troll stays in play through the opponent's turn as
        # a Duration, but only discounts on its owner's turn, so count the
        # current player's copies alone.
        owner = self.turn_player if self.players else None
        if owner is not None:
            # Every duration entry is one active reduction (a Throne Roomed
            # Troll is queued twice). A Troll still in in_play that is also
            # queued in duration is the same physical card, not a second one.
            bt_count = sum(
                1 for c in owner.duration if c.name == "Bridge Troll"
                and not getattr(c, "permanent_set_aside", False)
                and not getattr(c, "virtual_supply_play", False)
            )
            bt_count += sum(
                1
                for c in owner.in_play
                if c.name == "Bridge Troll" and c not in owner.duration
            )
            if bt_count:
                cost -= bt_count

        return max(0, cost)

    def _can_pay_for_card(self, player, card, available_coins):
        if card.cost.potions > player.potions:
            return False
        return self.get_card_cost(player, card) <= available_coins or (
            card.name == "Animal Fair" and any(self.is_action(c) for c in player.hand)
        )

    def can_buy_from_black_market(self, player, card):
        return (
            not player.debt and not player.mission_no_buy_turn
            and card.name not in player.banned_buys
            and not (player.cannot_buy_actions and self.is_action(card))
            and card.may_be_bought(self)
            and self._can_pay_for_card(player, card, player.coins + player.coin_tokens)
        )

    def _purchase_coin_cost(self, player, card):
        """Commit any alternate payment. Printed costs and free gains stay unchanged."""
        cost = self.get_card_cost(player, card)
        if card.name != "Animal Fair":
            return cost
        can_pay = player.coins + player.coin_tokens >= cost
        actions = [c for c in player.hand if self.is_action(c)]
        if actions:
            chosen = player.ai.choose_animal_fair_payment(self, player, list(actions), can_pay)
            if chosen not in actions and not can_pay:
                chosen = actions[0]
            if chosen in actions:
                player.hand.remove(chosen)
                self.trash_card(player, chosen)
                return 0
        if not can_pay:
            raise ValueError("Animal Fair requires payment or an Action in hand")
        return cost

    def _get_affordable_cards(self, player, *, available_coins=None):
        """Legal buys at current or read-only projected spendable currency.

        The default includes coins and Coin tokens. A projection changes only
        the currency ceiling; Debt, Potion and buy restrictions remain live.
        """

        if player.debt > 0:
            return []

        # Adventures Mission: on the extra turn granted by Mission, the player
        # cannot buy cards.
        if getattr(player, "mission_no_buy_turn", False):
            return []

        affordable = []
        if available_coins is None:
            available_coins = player.coins + player.coin_tokens

        for card_name, count in self.supply.items():
            if count > 0:
                # Dark Ages: ordered piles ("Knights", "Ruins") expose the
                # top card as the buyable entry. Ruins is never normally
                # buyable, but Knights is.
                if card_name in self.pile_order:
                    top = self.top_of_pile(card_name)
                    if top is None:
                        continue
                    card = top
                    # The top card of an ordered pile is implicitly buyable
                    # (Knights). Ruins is never bought directly — the only
                    # pile_order pile players can buy from is Knights.
                    pile_buyable = card_name == "Knights"
                else:
                    card = get_card(card_name)
                    pile_buyable = card.may_be_bought(self)
                if (
                    self._can_pay_for_card(player, card, available_coins)
                    and pile_buyable
                    and card_name not in player.banned_buys
                    and (not player.cannot_buy_actions or not self.is_action(card))
                ):
                    affordable.append(card)

        for event in self.events:
            if (
                event.cost.coins <= available_coins
                and event.cost.potions <= player.potions
                and event.may_be_bought(self, player)
            ):
                affordable.append(event)

        for project in self.projects:
            if (
                project not in player.projects
                and project.cost.coins <= available_coins
                and project.cost.potions <= player.potions
                and project.may_be_bought(self, player)
            ):
                affordable.append(project)

        return affordable

    def _prompt_overpay(self, player, card) -> int:
        """Ask the AI whether to overpay when buying ``card``, deduct the cost,
        and return the chosen amount. Does not invoke ``on_overpay`` itself —
        callers must do that after the card is gained.

        Treats ``coin_tokens`` as spendable currency alongside ``player.coins``,
        matching how cost payment works elsewhere in the engine.
        """
        if getattr(card, "is_event", False) or getattr(card, "is_project", False):
            return 0
        if not card.may_overpay(self):
            return 0

        max_overpay = max(0, player.coins + player.coin_tokens)
        if max_overpay <= 0:
            return 0

        chosen = player.ai.choose_overpay_amount(self, player, card, max_overpay)
        amount = max(0, min(int(chosen or 0), max_overpay))
        if amount <= 0:
            return 0

        coins_spent = min(player.coins, amount)
        tokens_spent = amount - coins_spent
        player.coins -= coins_spent
        player.coin_tokens -= tokens_spent
        player.coins_spent_this_turn += amount
        self.log_callback(
            (
                "action",
                player.ai.name,
                f"overpays {amount} for {card}",
                {
                    "overpay": amount,
                    "remaining_coins": player.coins,
                    "remaining_coin_tokens": player.coin_tokens,
                },
            )
        )
        return amount

    def _complete_purchase(self, player, card):
        """Helper to complete a card purchase."""
        cost = self._purchase_coin_cost(player, card)
        coins_spent = min(player.coins, cost)
        tokens_spent = max(0, cost - coins_spent)
        player.buys -= 1
        player.coins_spent_this_turn += cost
        player.coins -= coins_spent
        player.coin_tokens -= tokens_spent
        player.potions -= card.cost.potions
        if card.cost.debt:
            player.debt += card.cost.debt
        self.supply[card.name] -= 1

        overpay_amount = self._prompt_overpay(player, card)

        card.on_buy(self)
        gained_card = self.gain_card(player, card)

        if overpay_amount > 0:
            card.on_overpay(
                self, player, overpay_amount, gained_card=gained_card
            )

        if player.goons_played:
            player.vp_tokens += player.goons_played

        if getattr(player, "merchant_guilds_played", 0):
            player.coin_tokens += player.merchant_guilds_played

        self._trigger_haggler_bonus(player, card)

    def _cards_retained_in_play(self, player: PlayerState) -> set:
        """Cards that stay in play through this Clean-up.

        Pending Durations the player still owns and that have not already
        left play (a Bonfire may have trashed one), plus, transitively, any
        multiplier (Throne Room, King's Court) whose ``duration_targets``
        include a retained card.
        """
        owned = set(player.all_cards())
        moved_from_play = {
            card for zone in player._physical_card_zones()
            if zone is not player.in_play for card in zone
        }
        retained = {
            card for card in player.duration + player.multiplied_durations
            if getattr(card, "virtual_supply_play", False)
            or getattr(card, "permanent_set_aside", False)
            or (card in owned and card not in moved_from_play)
        }
        from .inheritance import InheritedPlay, reconcile_duration_owners

        reconcile_duration_owners(player)
        retained.update(play for plays in player.inherited_duration_plays.values() for play in plays)
        candidates = set(player.in_play)
        pending = list(candidates)
        while pending:
            for target in getattr(pending.pop(), "duration_targets", []):
                if (isinstance(target, InheritedPlay) or getattr(target, "virtual_supply_play", False)) and target not in candidates:
                    candidates.add(target)
                    pending.append(target)
        changed = True
        while changed:
            changed = False
            for card in candidates:
                if card not in retained and any(
                    target in retained for target in getattr(card, "duration_targets", [])
                ):
                    retained.add(card)
                    changed = True
        return retained

    def handle_cleanup_phase(self):
        """Resolve ordered cleanup effects, redraw, and advance the turn."""
        from dominion.game.cleanup import cleanup_turn

        cleanup_turn(self)

    def play_turn(self):
        """Execute a single player's turn."""
        if self.is_game_over():
            return

        recording = getattr(self, "_direct_game", None)
        if recording and recording.start is None:
            recording.begin(self)
        if self.phase == "start":
            self.handle_start_phase()
        elif self.phase == "action":
            self.handle_action_phase()
        elif self.phase == "treasure":
            self.handle_treasure_phase()
        elif self.phase == "buy":
            self.handle_buy_phase()
        elif self.phase == "night":
            self.handle_night_phase()
        elif self.phase == "cleanup":
            self.handle_cleanup_phase()
        if recording:
            recording.observe(self)

    def _normal_game_end_reached(self) -> bool:
        """True when the standard game-end condition currently holds.

        Unlike :meth:`is_game_over`, this is a pure inspection of the
        supply: the Province pile is empty, the Colony pile is empty
        (when in use), or three supply piles are gone. It deliberately
        ignores mid-turn / Fleet sequencing so it can be used to predict
        the effect of a *prospective* gain during a player's buy phase.

        Unlike :meth:`is_game_over`, a pile only counts as depleted if it
        is actually present in the supply: a board with no Province pile
        (only seen in minimal test setups) is not "game over" here.
        """
        province_depleted = "Province" in self.supply and self.supply["Province"] == 0
        colony_depleted = "Colony" in self.supply and self.supply["Colony"] == 0
        return province_depleted or colony_depleted or self.empty_piles >= 3

    def _buy_could_end_game(self, player: PlayerState, card: Card) -> bool:
        """Loose, cheap pre-check for whether a buy could end the game.

        Triggers when the *next* buy could plausibly trip the standard
        end condition:

        * Province / Colony at ``<= 1`` — only the last copy ends the
          game via that pile, and no engine effect gains two of either
          in a single buy commit.
        * ``empty_piles >= 2`` — a single buy with Hoard, Border
          Village, Hill Fort, etc. can empty a third pile via
          side-effect gains, so this stays at two-piles-already-empty.

        Tightening the Province/Colony thresholds from ``<= 2`` to
        ``<= 1`` roughly halves the deep-copy frequency near the end of
        the game without weakening correctness: anything the looser
        gate caught at Province=2 also satisfies one of the two
        retained conditions (the very next Province buy hits Province=1,
        and any side-effect chain that could end the game from
        Province=2 must first traverse the empty_piles trigger).
        """
        if "Province" in self.supply and self.supply["Province"] <= 1:
            return True
        if "Colony" in self.supply and self.supply["Colony"] <= 1:
            return True
        if self.empty_piles >= 2:
            return True
        return False

    def _all_decision_hooks_pure(self) -> bool:
        """True iff every player's AI can be safely queried on a clone."""
        return all(
            getattr(player.ai, "decision_hooks_are_pure", True)
            for player in self.players
        )

    def _supply_pile_name(self, card: Card) -> str:
        """Return the supply key whose count a buy/gain of ``card`` decrements.

        Knights resolve against the shared ``Knights`` pile rather than a
        per-Sir pile; everything else uses the card's own name.
        """
        if getattr(card, "is_knight", False) and "Knights" in self.pile_order:
            return "Knights"
        return card.name

    def _losing_pileout_allowed(self, player: PlayerState) -> bool:
        """Whether ``player`` has opted out of the game-losing-buy guard.

        A strategy (or a bare AI, for tests) may set
        ``allow_losing_pileout = True`` to deliberately end the game even
        when behind — e.g. to deny an opponent a megaturn.
        """
        ai = getattr(player, "ai", None)
        if getattr(ai, "allow_losing_pileout", False):
            return True
        strategy = getattr(ai, "strategy", None)
        return bool(getattr(strategy, "allow_losing_pileout", False))

    def gain_would_lose_game(self, player: PlayerState, card: Card) -> bool:
        """True if a real buy of ``card`` would end the game while not ahead."""
        if self._losing_pileout_allowed(player):
            return False

        if not self._all_decision_hooks_pure():
            return False

        if not self._buy_could_end_game(player, card):
            return False

        pile = self._supply_pile_name(card)
        if self.supply.get(pile, 0) <= 0:
            return False

        rng_state = random.getstate()
        try:
            clone = copy.deepcopy(self)
            player_index = next(
                i for i, candidate in enumerate(self.players) if candidate is player
            )
            clone_player = clone.players[player_index]
            clone_card = (
                card
                if getattr(card, "is_event", False) or getattr(card, "is_project", False)
                else get_card(card.name)
            )
            clone._commit_buy(clone_player, clone_card)
            from .cleanup import return_encampments
            return_encampments(clone)

            if not clone._normal_game_end_reached():
                return False
            my_vp = clone_player.get_victory_points(clone)
            opp_best = max(
                (
                    p.get_victory_points(clone)
                    for p in clone.players
                    if p is not clone_player
                ),
                default=0,
            )
            return my_vp <= opp_best
        finally:
            random.setstate(rng_state)

    def _choose_safe_buy(
        self, player: PlayerState, affordable: list[Card]
    ) -> Card | None:
        """Ask the AI for a buy, vetoing choices that would lose the game.

        When a chosen card would end the game while the player is not
        ahead, it is removed from the offered set and the AI is asked
        again, so the strategy's *next* preference is honoured. If every
        affordable card is a game-losing ender, the player buys nothing.
        """
        candidates = list(affordable)
        while candidates:
            choice = player.ai.choose_buy(self, candidates + [None])
            if choice is None:
                return None
            if choice not in candidates:
                # Defensive: AI returned something outside the offered
                # set; trust it rather than risk an infinite loop.
                return choice
            if self.gain_would_lose_game(player, choice):
                candidates = [c for c in candidates if c.name != choice.name]
                continue
            return choice
        return None

    def is_game_over(self, *, ignore_turn_limit: bool = False) -> bool:
        """Check if the game is over.

        The game ends if:
        1. Province pile is empty
        2. Colony pile is empty, when Colonies are in the supply
        3. Any three supply piles are empty
        4. Maximum turns (100) reached to prevent infinite games

        ``ignore_turn_limit`` allows the RL environment to reach its next
        decision for value bootstrapping; ordinary games retain the safety cap.

        Returns:
            bool: True if the game is over, False otherwise
        """
        # Update turn count in metrics
        if self.logger:
            self.logger.current_metrics.turn_count = self.turn_number

        province_depleted = self.supply.get("Province", 0) == 0
        colony_depleted = "Colony" in self.supply and self.supply.get("Colony", 0) == 0
        normal_end = province_depleted or colony_depleted or self.empty_piles >= 3

        # If the current player is mid-turn (has not yet finished cleanup),
        # never short-circuit into the Fleet extra round or game-end logic.
        # The current turn must complete first so end-of-turn / between-turn
        # effects (Empires Donate, Outpost handoff, duration draws, etc.)
        # actually resolve. Without this guard, ``is_game_over`` would switch
        # to a Fleet player's start phase between this player's buy and
        # cleanup phases, dropping their pending Donate.
        mid_turn = self.phase != "start" and (
            normal_end or self.fleet_extra_round_active or self.turn_number > GAME_TURN_LIMIT
        )
        if mid_turn:
            return False

        # Renaissance Fleet: if normal end-game would trigger and any player
        # owns Fleet, grant one extra round to all Fleet owners before the
        # game actually ends. Non-Fleet owners are skipped during this round.
        if (
            normal_end
            and not self.fleet_extra_round_active
            and any(
                any(getattr(p, "name", "") == "Fleet" for p in pl.projects)
                for pl in self.players
            )
        ):
            self.fleet_extra_round_active = True
            # Build the queue starting from the player whose turn is next
            # (i.e. the seat after the player who triggered game end).
            # ``current_player_index`` already points to that next seat
            # because cleanup advances it before is_game_over runs.
            n = len(self.players)
            start = self.current_player_index % n if n else 0
            ordered = [self.players[(start + i) % n] for i in range(n)]
            self.fleet_extra_players = [
                pl for pl in ordered
                if any(getattr(p, "name", "") == "Fleet" for p in pl.projects)
            ]
            self.log_callback("Fleet: extra round of turns for Fleet owners")
            # Move directly to the first Fleet player and resume play.
            if self.fleet_extra_players:
                self.current_player_index = self.players.index(
                    self.fleet_extra_players[0]
                )
                self.phase = "start"
            return False

        # If we are inside the Fleet extra round, end only once every Fleet
        # owner has taken their bonus turn.
        if self.fleet_extra_round_active:
            if self.fleet_extra_players:
                return False
            self._update_final_metrics()
            self.log_callback("Game over (after Fleet extra round)")
            return True

        # 1. Province pile empty
        if province_depleted:
            self._update_final_metrics()
            self.log_callback("Game over: Provinces depleted")
            return True

        # 2. Colony pile empty, if present
        if colony_depleted:
            self._update_final_metrics()
            self.log_callback("Game over: Colonies depleted")
            return True

        # 3. Three supply piles empty
        empty_piles = self.empty_piles
        if empty_piles >= 3:
            self._update_final_metrics()
            self.log_callback("Game over: Three piles depleted")
            return True

        # 4. Hard turn limit (training may advance to its next decision).
        if not ignore_turn_limit and self.turn_number > GAME_TURN_LIMIT:
            self._update_final_metrics()
            self.log_callback("Game over: Maximum turns reached")
            return True

        return False

    def player_is_stuck(self, player: PlayerState) -> bool:
        """Check if a player is stuck with no valid moves."""
        has_actions = any(self.is_action(card) for card in player.hand)
        has_treasures = any(self.is_treasure(card) for card in player.hand)
        can_buy_copper = self.supply.get("Copper", 0) > 0

        total_cards = len(player.hand) + len(player.deck) + len(player.discard) + len(player.in_play)
        has_cards_to_draw = total_cards > 0

        return not (has_actions or has_treasures or can_buy_copper or has_cards_to_draw)

    def reveal_card(self, player, card):
        """Notify the revealing player. Looking at or drawing a card is separate."""
        react = getattr(card, "on_reveal", None)
        if react is not None:
            react(self, player)
        return card

    def reveal_cards(self, player, cards):
        for card in cards:
            self.reveal_card(player, card)

    def draw_cards(self, player: PlayerState, count: int) -> list[Card]:
        """Draw cards for a player and log the result."""
        drawn = player.draw_cards(count)
        if drawn:
            context = {
                "drawn_cards": [c.name for c in drawn],
                "new_hand": [c.name for c in player.hand],
            }
            card_desc = "card" if len(drawn) == 1 else "cards"
            self.log_callback(
                (
                    "action",
                    player.ai.name,
                    f"draws {len(drawn)} {card_desc}",
                    context,
                )
            )
        return drawn

    def discard_card(self, player: PlayerState, card: Card, *, from_cleanup: bool = False) -> None:
        """Move ``card`` to the discard pile and handle discard reactions."""

        player.discard.append(card)
        if not from_cleanup:
            self._handle_discard_reactions(player, card)
        self._handle_friendly_discard(player, card)

    def _handle_friendly_discard(self, player: PlayerState, card: Card) -> None:
        """Friendly: gain a copy from this pile when a Friendly card is discarded."""
        if self.pile_trait(card.name) != "Friendly":
            return
        if getattr(self, "_friendly_processing", False):
            return
        self._friendly_processing = True
        try:
            gained = self.take_top_supply_card(self.supply_pile_key(card.name), for_gain=True)
            if gained is not None:
                self.gain_card(player, gained)
        finally:
            self._friendly_processing = False

    def discard_cards(
        self,
        player: PlayerState,
        cards: list[Card],
        *,
        from_cleanup: bool = False,
    ) -> None:
        """Discard each card in ``cards`` for ``player``."""

        for card in cards:
            self.discard_card(player, card, from_cleanup=from_cleanup)

    def _handle_discard_reactions(self, player: PlayerState, card: Card) -> None:
        """Resolve reactions that trigger when a card is discarded."""

        from ..cards.registry import get_card

        if card.name == "Tunnel" and self.supply.get("Gold", 0) > 0:
            self.supply["Gold"] -= 1
            self.gain_card(player, get_card("Gold"))
        elif card.name == "Weaver":
            if not player.ai.should_play_weaver_on_discard(self, player, card):
                return
            if card in player.discard:
                self.play_action_from_zone_indirectly(player, card, player.discard)
            elif card in player.hand:
                self.play_action_from_hand_indirectly(player, card)
        elif hasattr(card, "react_to_discard"):
            card.react_to_discard(self, player)

    def give_curse_to_player(self, player, *, to_hand: bool = False):
        """Gain a Curse to its declared destination, honoring gain reactions."""
        from ..cards.registry import get_card

        if self.supply.get("Curse", 0) <= 0:
            return False
        self.supply["Curse"] -= 1
        self.gain_card(player, get_card("Curse"), to_hand=to_hand)
        return True

    def _ensure_hex_deck(self) -> None:
        from dominion.hexes import create_hex_deck

        if not self.hex_deck:
            if self.hex_discard:
                self.hex_deck = list(self.hex_discard)
                random.shuffle(self.hex_deck)
                self.hex_discard = []
            else:
                self.hex_deck = create_hex_deck()

    def draw_hex(self) -> Optional[str]:
        """Draw the next Hex name from the Hex deck, shuffling if needed."""

        self._ensure_hex_deck()
        if not self.hex_deck:
            return None
        return self.hex_deck.pop()

    def resolve_hex(self, player: PlayerState, hex_name: str) -> None:
        """Apply the Hex ``hex_name`` to ``player`` and log the result."""

        if not hex_name:
            return

        from dominion.hexes import resolve_hex

        self.log_callback(("action", player.ai.name, f"receives Hex: {hex_name}", {}))
        resolve_hex(hex_name, self, player)

    def discard_hex(self, hex_name: Optional[str]) -> None:
        """Place a revealed Hex into the Hex discard pile."""

        if hex_name:
            self.hex_discard.append(hex_name)

    def give_hex_to_player(self, player):
        """Give the targeted player the next Hex from the Hex deck."""

        hex_name = self.draw_hex()
        if not hex_name:
            return None

        self.resolve_hex(player, hex_name)
        self.discard_hex(hex_name)
        return hex_name

    # ---- Nocturne Boons ----

    def _ensure_boons_deck(self) -> None:
        from dominion.boons import create_boons_deck

        if not self.boons_deck:
            if self.boons_discard:
                self.boons_deck = list(self.boons_discard)
                random.shuffle(self.boons_deck)
                self.boons_discard = []
            else:
                self.boons_deck = create_boons_deck()

    def draw_boon(self) -> Optional[str]:
        """Draw the next Boon from the Boons deck, shuffling if needed.

        Excludes any Boons currently set aside for Druid or held as a
        persistent active Boon by any player (they are not in the deck).
        """

        self._ensure_boons_deck()
        # Remove any Boon names that are reserved by Druid or actively held
        # by a player from the deck so they aren't drawn.
        reserved: set[str] = set(self.druid_boons)
        for p in self.players:
            for b in getattr(p, "active_boons", []):
                reserved.add(b)
        while self.boons_deck and self.boons_deck[-1] in reserved:
            self.boons_deck.pop()
            self._ensure_boons_deck()
        if not self.boons_deck:
            return None
        return self.boons_deck.pop()

    def discard_boon(self, boon_name: Optional[str]) -> None:
        if boon_name:
            self.boons_discard.append(boon_name)

    def resolve_boon(self, player: PlayerState, boon_name: str, *, times: int = 1) -> None:
        """Apply Boon ``boon_name`` to ``player`` and log it."""

        if not boon_name:
            return
        from dominion.boons import resolve_boon, is_persistent_boon

        # Pixie resolves one physical Boon twice, then returns or keeps it once.
        for _ in range(times):
            self.log_callback(("action", player.ai.name, f"receives Boon: {boon_name}", {}))
            resolve_boon(boon_name, self, player)

        if is_persistent_boon(boon_name):
            # Persistent Boons hang on the player; they will be returned to
            # the Boons discard pile at start of their next turn.
            if not hasattr(player, "active_boons"):
                player.active_boons = []
            player.active_boons.append(boon_name)
            if boon_name == "The River's Gift" and times > 1:
                # Remember every receipt; the physical Boon is kept only once.
                player.extra_rivers_gift_draws = (
                    getattr(player, "extra_rivers_gift_draws", 0) + times - 1
                )
        else:
            self.discard_boon(boon_name)

    def receive_boon(self, player: PlayerState) -> Optional[str]:
        """Draw and resolve a Boon for ``player``."""

        boon = self.draw_boon()
        if not boon:
            return None
        self.resolve_boon(player, boon)
        return boon

    def setup_druid_boons(self) -> None:
        """Set aside 3 random Boons for Druid for the duration of the game."""

        self._ensure_boons_deck()
        chosen: list[str] = []
        for _ in range(3):
            if not self.boons_deck:
                self._ensure_boons_deck()
            if not self.boons_deck:
                break
            chosen.append(self.boons_deck.pop())
        self.druid_boons = chosen

    def gain_from_supply(
        self,
        player: PlayerState,
        card_name: str,
        *,
        destination: Literal["discard", "deck", "hand"] = "discard",
        gain_observer=None,
    ) -> Card | None:
        """Take an exposed Supply card and resolve its gain and reactions.

        Callers select a specific card name and enforce the effect's cost and
        type restrictions; they must not decrement supply themselves. An empty,
        absent, reserved, non-Supply, or now-covered target returns None without
        gaining a different member of its pile. Knights and Ruins use the name
        of the exposed card, not their placeholder pile name.

        The destination is the initial location; reactions may replace, move,
        or trash the returned card. ``gain_observer`` receives the actual gain
        after replacement, before on-gain exchanges; it must only observe it.
        Resolution errors propagate: this operation
        does not roll back effects of reactions that have already run.
        """
        if destination not in {"discard", "deck", "hand"}:
            raise ValueError(f"Invalid gain destination: {destination!r}")
        pile = self.supply_pile_key(card_name)
        if (
            (pile not in self.supply and card_name not in self.supply)
            or pile in self.non_supply_pile_names
            or card_name in self.non_supply_pile_names
            or self._is_ferryman_reserved_pile_name(card_name)
        ):
            return None
        if self.top_supply_card(pile) != card_name:
            return None
        card = self.take_top_supply_card(pile, for_gain=True)
        if card is None:
            return None
        return self.gain_card(
            player, card, from_supply=True,
            to_deck=destination == "deck", to_hand=destination == "hand",
            gain_observer=gain_observer,
        )

    def gain_card(
        self,
        player: PlayerState,
        card: Card,
        to_deck: bool = False,
        from_supply: bool = True,
        to_hand: bool = False,
        *,
        gain_observer=None,
        to_zone: list[Card] | None = None,
    ) -> Card | None:
        """Gain into the source's initial destination, then resolve gain effects.

        New Supply gainers should call ``gain_from_supply`` instead. This
        lower-level entry point also supports already-removed cards and gains
        from other locations, including legacy purchase and card-effect paths.

        ``from_supply=True`` means the caller already decremented Supply;
        False identifies gains from other locations. Trader returns its target
        to its pile regardless of the gain's origin, including from the trash.

        ``to_zone`` declares a source-specific initial zone (for example,
        Blockade's set-aside area), before any gain effects resolve. Explicit
        destinations override a card's printed default gain placement.

        The return value follows the physical card received after an exchange,
        for compatibility with Changeling/Trader callers. Use ``gain_observer``
        for the original gain's identity/types in follow-up bonuses.

        If the player has matching cards on their Exile mat, the gain still
        happens, and the player may then discard all Exiled copies (the
        Menagerie Exile rule), decided by ``should_discard_exiled_copies``.
        """

        if (
            from_supply
            and self._is_ferryman_reserved_pile_name(card.name)
            and not getattr(self, "_allow_ferryman_pile_gain", False)
        ):
            # Ferryman's set-aside pile is tracked in self.supply but is not
            # a normal Supply pile. Callers using from_supply=True have
            # already decremented; put the copy back and refuse the gain.
            self._restore_to_supply_pile(card)
            return None

        # Reconcile a caller's Supply decrement before on-gain effects can
        # return another member of the same physical pile.
        if from_supply and card.name in self.supply:
            self.top_supply_card(card.name)
        searches = ()
        if from_supply and (self.supply.get(card.name) == 0 or card.is_knight or card.is_ruins):
            from .duration_triggers import claim_searches

            searches = claim_searches(self, self._resolve_changeling_pile_name(card))
        actual_card = card
        # A source's explicit destination overrides a card's printed default.
        if to_zone is not None:
            if to_deck or to_hand:
                raise ValueError("to_zone cannot be combined with to_deck/to_hand")
            if not any(to_zone is zone for zone in (
                player.hand, player.deck, player.discard, player.pending_gain_set_aside
            )):
                raise ValueError("to_zone must be an owned gain destination")
            destination = to_zone
        elif to_deck:
            destination = player.deck
        elif to_hand:
            destination = player.hand
        else:
            destination = getattr(player, card.default_gain_destination)
        destination_is_deck = destination is player.deck

        # Observe the original gain before on-gain exchanges. Neither Trader's
        # Silver nor an exchanged Changeling is the card that was gained.
        if gain_observer is not None:
            gain_observer(actual_card)
        actual_card.returned_to_supply = False

        # Only abilities already active when this gain happens can react to
        # it. Playing a gained card can register effects for later (including
        # nested) gains, but cannot add triggers to this gain in progress.
        in_play_at_gain = list(player.in_play)
        cargo_ship_at_gain = in_play_at_gain + list(player.virtual_gain_effects)
        owner_gain_cards = list(dict.fromkeys(
            in_play_at_gain + [c for c in player.duration if not getattr(c, "virtual_supply_play", False)]
        ))
        allies_gain_effects = tuple(getattr(player, "allies_gain_effects", []))

        # Menagerie Exile rule: gaining a card lets the player discard ALL
        # copies of it from Exile — in addition to the gain, never instead
        # of it. Capture whether a copy was exiled before resolving, for
        # Gatekeeper's "already has an Exiled copy" check. An exchange does
        # not change this gain's identity to the received card.
        had_exiled_copy = any(c.name == actual_card.name for c in player.exile)

        if destination_is_deck:
            # PlayerState.draw_cards() draws with deck.pop(), so the end of
            # the list is the top of the deck.
            self._cover_gained_deck_top(player, actual_card)
            player.deck.append(actual_card)
        else:
            destination.append(actual_card)

        if not hasattr(self, "_gain_destinations"):
            self._gain_destinations = {}
        self._gain_destinations[actual_card] = destination

        # Galleria qualifies on the gain event's cost, before gain effects
        # can play Highway or another card that changes prices.
        from ..cards.allies._rules import effective_cost

        gained_cost = effective_cost(self, actual_card)
        self._record_gain_cost(player, gained_cost)

        # Record the Buy-phase gain before any on-gain hook runs: hooks can
        # nest further gains (Falconer reacting to a 2-type card, Border
        # Village, Messenger's own distribution), and "first card you gain
        # in your Buy phase" checks inside those nested gains must already
        # see this one. ``turn_player`` rather than ``current_player``: an
        # off-turn reactor gaining a card is not in its own Buy phase.
        if player is self.turn_player and self.phase == "buy":
            player.cards_gained_this_buy_phase += 1
            if self.is_action(actual_card) or self.is_treasure(actual_card):
                player.gained_action_or_treasure_this_buy_phase = True
            if actual_card.is_victory:
                player.gained_victory_this_buy_phase = True

        # Record the event before nested effects can gain more cards.
        if actual_card.name == "Gold":
            player.kintsugi_has_gained_gold = True
        if actual_card.is_victory:
            player.gained_victory_this_turn = True
        player.cards_gained_this_turn += 1
        player.cards_gained_this_turn_count += 1
        player.gained_cards_this_turn.append(actual_card.name)
        if actual_card.name != "Wayfarer":
            self.last_non_wayfarer_gain = actual_card.name

        from .gain_effects import resolve_gain_effects

        return resolve_gain_effects(
            self, player, actual_card, in_play=in_play_at_gain,
            cargo_ships=cargo_ship_at_gain, owner_cards=owner_gain_cards,
            allies_effects=allies_gain_effects, gained_cost=gained_cost,
            had_exiled_copy=had_exiled_copy, searches=searches,
        )

    def _record_gain_cost(self, player: PlayerState, gained_cost) -> None:
        """Record cost-based gain qualifications (Taskmaster's $5 gain).

        Resolve against the actual price before a gain can change costs or
        play another Taskmaster. Earlier gains cannot qualify later plays.
        Also used by gains that bypass gain_card(), such as Thief's.
        """
        if gained_cost.comparison_tuple() == (5, 0, 0):
            player.gained_five_this_turn = True
            player.waiting_taskmasters.clear()

    def _maybe_exchange_for_changeling(
        self, player: PlayerState, gained_card: Card, *, cost_at_gain=None
    ) -> Card:
        """If the player has the option, exchange ``gained_card`` for a Changeling.

        Returns whatever card now occupies the gain slot — either the
        original ``gained_card`` (no exchange) or the Changeling that
        replaced it. Exchanging means: the original card is returned to
        its supply pile, a Changeling is removed from the Changeling pile,
        and the Changeling is put into the discard pile (not gained).
        """

        if self.supply.get("Changeling", 0) <= 0:
            return gained_card
        if gained_card.name == "Changeling":
            return gained_card
        # Use the EFFECTIVE cost-at-gain (after Bridge/Highway/Quarry/Peddler
        # cost_modifier/etc.) rather than the printed cost. Cards like
        # Peddler, Destrier, and Wayfarer have variable cost: their printed
        # `cost.coins` is much higher than what they actually cost in many
        # game states, and Changeling's "$3+" trigger applies to the actual
        # gain-time cost.
        if cost_at_gain is None:
            cost_at_gain = self.get_card_cost(player, gained_card)
        if cost_at_gain < 3:
            return gained_card
        # Changeling's exchange requires returning the gained card to its
        # pile. If the gained card has no Supply pile to return to (e.g.
        # Zombies live in `nocturne_trash_piles` and may end up in `trash`,
        # Spirits live in non-supply piles, etc.), the exchange is simply
        # unavailable — otherwise the card would silently vanish from the
        # game. Skip exchange in that case rather than try to route the
        # card back to its non-supply origin.
        #
        # Ordered piles (Knights, Ruins) use a single supply key
        # ("Knights"/"Ruins") that does NOT match the gained card's name
        # (e.g. "Sir Martin"). Resolve the owning pile by checking
        # is_knight/is_ruins first, then falling back to a pile_order scan.
        if not self.can_return_to_pile(gained_card):
            return gained_card
        # Exchanges may also return a card initially gained set aside, but
        # cannot follow it after another gain effect has moved it away.
        zone = self.gain_destination(gained_card)
        if zone is None or gained_card not in zone:
            return gained_card

        if not player.ai.should_exchange_changeling(self, player, gained_card):
            return gained_card

        from ..cards.registry import get_card

        # Stop-moving also applies to the returned card. The exchange itself
        # always puts Changeling in discard, including an initial deck/hand gain.
        if not self._remove_gained_card_from_zones(player, gained_card):
            return gained_card
        # Return the gained card to its Supply pile. For ordered piles
        # (Knights, Ruins) push the card name back onto the top of
        # pile_order so it's the next card to come off; for normal piles
        # just bump the count.
        self._restore_to_supply_pile(gained_card)
        # Take a Changeling from the Changeling pile.
        self.supply["Changeling"] -= 1
        changeling = get_card("Changeling")
        player.discard.append(changeling)
        self.notify_supply_removal("Changeling")
        self.log_callback(
            ("action", player.ai.name, f"exchanges {gained_card} for Changeling", {})
        )
        return changeling

    def _resolve_changeling_pile_name(self, gained_card: Card) -> str | None:
        """Find the Supply pile key that owns ``gained_card``, or None.

        Direct supply name first; then is_knight/is_ruins for the
        Dark Ages ordered piles whose key is "Knights"/"Ruins" rather
        than the specific card name; then a generic pile_order scan to
        catch any other ordered-pile arrangement. Returns None for cards
        that have no Supply origin (Zombies, Spirits, Wish, Bat, Ghost,
        Madman, Mercenary in their non-supply states, etc.) so the
        caller can skip the exchange rather than letting the card vanish.
        """

        if gained_card.name in self.supply:
            return gained_card.name
        if gained_card.is_knight and "Knights" in self.supply:
            return "Knights"
        if gained_card.is_ruins and "Ruins" in self.supply:
            return "Ruins"
        for pile_key, names in self.pile_order.items():
            if gained_card.name in names and pile_key in self.supply:
                return pile_key
        return None

    def can_return_to_pile(self, card):
        return CardType.LOOT in card.types or self._resolve_changeling_pile_name(card) is not None

    def _restore_to_supply_pile(self, card: Card) -> bool:
        """Restore one copy of ``card`` to its Supply pile.

        Update both counts and physical order immediately, including named
        split piles and placeholder piles (Knights, Ruins). Returns True if
        a pile was actually restored, False otherwise.
        """

        if CardType.LOOT in card.types:
            if self.loot_pile is None:
                self._setup_loot()
            self.loot_pile.append(card)
            card.returned_to_supply = True
            if card.name in self.supply:
                self.supply[card.name] += 1
            return True
        pile_name = self._resolve_changeling_pile_name(card)
        if pile_name is None:
            return False
        from .supply_piles import stack

        # Reconcile earlier removals before recording this return. Counts
        # alone cannot reconstruct the order of differently named returns.
        pile = stack(self, pile_name)
        self.supply[pile_name] = self.supply.get(pile_name, 0) + 1
        pile.append(card.name)
        # Supply stores counts/names, so retain a tombstone on references still
        # needed for delayed instructions instead of counting them as owned.
        card.returned_to_supply = True
        return True

    def _handle_sailor_gain(self, player: PlayerState, gained_card: Card) -> None:
        """Trigger Sailor's "may play this gain" effect for the gainer's own gains."""
        if getattr(player, "sailor_play_uses", 0) <= 0:
            return
        for card in list(player.duration):
            if card.name == "Sailor" and hasattr(card, "on_gain_for_owner"):
                if card.on_gain_for_owner(self, player, gained_card):
                    return

    def _handle_trait_on_gain(self, player: PlayerState, gained_card: Card) -> None:
        """Resolve Plunder Trait reactions to a gain."""
        from ..cards.registry import get_card

        trait = self.pile_trait(gained_card.name)
        if trait == "Cursed":
            self.gain_loot(player)
            self.give_curse_to_player(player)

        if trait == "Rich":
            if self.supply.get("Silver", 0) > 0:
                self.supply["Silver"] -= 1
                self.gain_card(player, get_card("Silver"))

        if trait == "Hasty":
            # Hasty: gained card is set aside and played at the start of the
            # next turn, regardless of which zone the card landed in (gains
            # to hand via Mining Road / Artisan-style effects still trigger
            # Hasty per the Trait's text).
            zone = None
            if gained_card in player.discard:
                zone = player.discard
            elif gained_card in player.deck:
                zone = player.deck
            elif gained_card in player.hand:
                zone = player.hand
            if zone is not None:
                zone.remove(gained_card)
                self.hasty_set_aside.setdefault(id(player), []).append(gained_card)

        if gained_card.name == "Province":
            fawning_pile = self.trait_piles.get("Fawning")
            if fawning_pile:
                card = self.take_top_supply_card(fawning_pile, for_gain=True)
                if card is not None:
                    self.gain_card(player, card)

    def _setup_loot(self):
        from dominion.cards.plunder import LOOT_CARD_NAMES

        # Hand-built states may specify a partial (even empty) inventory.
        explicit = [name for name in LOOT_CARD_NAMES if name in self.supply]
        self.non_supply_pile_names.update(explicit)
        self.loot_pile = [
            get_card(name) for name in (explicit or LOOT_CARD_NAMES)
            for _ in range(self.supply[name] if explicit else 2)
        ]
        random.shuffle(self.loot_pile)

    def gain_loot(self, player, *, to_hand=False, play=False):
        """Draw from the same face-down, non-Supply pile for every source."""
        if self.loot_pile is None:
            self._setup_loot()
        if not self.loot_pile:
            return None
        loot = self.loot_pile.pop()
        if loot.name in self.supply:
            self.supply[loot.name] -= 1
        result = self.gain_card(player, loot, from_supply=False, to_hand=to_hand)
        if play and self.gain_is_movable(player, loot):
            self._remove_gained_card_from_zones(player, loot)
            player.in_play.append(loot)
            self.play_treasure_indirectly(player, loot)
        return result

    def _handle_mirror_gain(self, player: PlayerState, gained_card: Card) -> None:
        if not self.is_action(gained_card):
            return
        pending = self.mirror_pending.get(id(player), 0)
        if pending <= 0:
            return
        self.mirror_pending[id(player)] = 0
        pile = self.supply_pile_key(gained_card.name)
        if (
            pile in self.non_supply_pile_names
            or self.top_supply_card(pile) != gained_card.name
        ):
            return
        copy = self.take_top_supply_card(pile, for_gain=True)
        if copy is not None:
            self.gain_card(player, copy)

    def _begin_card_play(self, player, card):
        """Reserve Landing Parties before a first play can play another card."""
        if player.played_card_this_turn:
            return ()
        player.played_card_this_turn = True
        if not player.duration or not self.is_treasure(card):
            return ()
        return [c for c in player.duration if c.name == "Landing Party"]

    def _finish_landing_parties(self, player, landings):
        for source in landings:
            if source in player.duration:
                player.duration.remove(source)
            if source in player.in_play:
                player.in_play.remove(source)
                self._cover_gained_deck_top(player, source)
                player.deck.append(source)

    def _handle_deliver_gain(self, player: PlayerState, gained_card: Card) -> None:
        """Handle a Deliver event "set aside next gain" trigger.

        Each Deliver buy queues exactly one set-aside; subsequent Delivers
        stack. Per the rules, the trigger applies to *the next card you
        gain this turn* — so the trigger is consumed by the very next
        gain, even if that card has already been moved out of the
        player's zones (e.g. trashed by Watchtower or exiled by
        Gatekeeper). When the card is still in a movable zone (discard,
        deck, or hand) it is stashed on ``player.deliver_set_aside`` to
        be returned to hand at the start of the next turn; otherwise we
        simply consume the pending count without setting anything aside.
        """
        if getattr(player, "deliver_pending_count", 0) <= 0:
            return
        # Always consume the trigger — Deliver locks onto the first gain
        # this turn regardless of where it ends up.
        player.deliver_pending_count -= 1
        # Find the gained card in any movable zone. If we cannot find it
        # (e.g. trashed/exiled), the trigger is still spent but there is
        # nothing to set aside.
        if gained_card in player.discard:
            player.discard.remove(gained_card)
        elif gained_card in player.deck:
            player.deck.remove(gained_card)
        elif gained_card in player.hand:
            player.hand.remove(gained_card)
        else:
            return
        player.deliver_set_aside.append(gained_card)

    def _handle_mining_road_gain(self, player: PlayerState, gained_card: Card) -> None:
        """Spend one Mining Road allowance to play this gained Treasure."""
        if player is not self.turn_player or player.mining_road_uses <= 0:
            return
        if not self.is_treasure(gained_card) or not self.gain_is_movable(player, gained_card):
            return
        hook = getattr(player.ai, "should_play_mining_road_treasure", None)
        if hook and not hook(self, player, gained_card):
            return
        player.mining_road_uses -= 1
        if self._remove_gained_card_from_zones(player, gained_card):
            player.in_play.append(gained_card)
            self._gain_destinations[gained_card] = None
            self.play_treasure_indirectly(player, gained_card)

    def _handle_gatekeeper_exile(
        self, player: PlayerState, card: Card, on_deck: bool, had_exiled_copy: bool, *, qualified=False
    ) -> None:
        """Exile a gained Action/Treasure if the player is under Gatekeeper attack."""
        if getattr(player, "gatekeeper_attacks", 0) <= 0:
            return
        if not qualified:
            from ..cards.gain_decisions import gained_card_types
            action, treasure, _ = gained_card_types(self, player, card)
            if not (action or treasure):
                return
        # The Exile predicate was captured at gain time, before nested gains.
        if had_exiled_copy:
            return

        # Gatekeeper cannot follow a gain moved away from its original zone.
        if self._remove_gained_card_from_zones(player, card):
            player.exile.append(card)

    def _handle_trader_exchange(
        self,
        player: PlayerState,
        original_card: Card,
        actual_card: Card,
        to_deck: bool,
        from_supply: bool = True,
    ) -> Card:
        """Exchange a still-available gained card; the Silver is not gained."""

        if self.supply.get("Silver", 0) <= 0:
            return actual_card

        if not any(card.name == "Trader" for card in player.hand):
            return actual_card

        if not player.ai.should_reveal_trader(self, player, original_card, to_deck=to_deck):
            return actual_card

        if not self.can_return_to_pile(original_card):
            return actual_card
        # The gain event owns stop-moving eligibility. This also protects
        # callers that try to exchange a card after a prior reaction moved it.
        if not self._remove_gained_card_from_zones(player, original_card):
            return actual_card
        self._restore_to_supply_pile(original_card)

        replacement = self.take_top_supply_card("Silver")
        player.discard.append(replacement)
        context = {
            "exchanged": original_card.name,
            "destination": "discard",
        }
        self.log_callback(("action", player.ai.name, "reveals Trader", context))
        return replacement

    def _trigger_invest_draw(self, card_name: str, gainer: PlayerState) -> None:
        """Resolve Invest event reactions for other players."""

        for other in self.players:
            if other is gainer:
                continue
            matches = [card for card in other.invested_exile if card.name == card_name]
            for _ in matches:
                self.draw_cards(other, 2)

    def _handle_on_buy_in_play_effects(
        self, player: PlayerState, bought_card: Card, gained_card: Card
    ) -> None:
        """Resolve cards like Hoard and Talisman that watch purchases."""

        if not player.in_play:
            return

        from ..cards.registry import get_card

        hoard_count = sum(1 for card in player.in_play if card.name == "Hoard")
        if hoard_count and bought_card.is_victory:
            for _ in range(hoard_count):
                if self.supply.get("Gold", 0) <= 0:
                    break
                self.supply["Gold"] -= 1
                self.gain_card(player, get_card("Gold"))

        talisman_count = sum(1 for card in player.in_play if card.name == "Talisman")
        if (
            talisman_count
            and not bought_card.is_victory
            and self.get_card_cost(player, bought_card) <= 4
        ):
            for _ in range(talisman_count):
                if self.supply.get(bought_card.name, 0) <= 0:
                    break
                self.supply[bought_card.name] -= 1
                self.gain_card(player, get_card(bought_card.name))

    def _handle_trade_route_token(self, gained_card: Card) -> None:
        """Move Trade Route tokens from piles to the mat when cards are gained."""

        if not self.trade_route_tokens_on_piles:
            return

        pile = self.supply_pile_key(gained_card.name)
        if self.trade_route_tokens_on_piles.get(pile):
            self.trade_route_tokens_on_piles[pile] = False
            self.trade_route_mat_tokens += 1

    def _handle_watchtower_reaction(self, player: PlayerState, gained_card: Card) -> None:
        """Offer Watchtower reactions for gains."""

        watchtowers = [card for card in player.hand if card.name == "Watchtower"]
        if not watchtowers:
            return

        decision = player.ai.choose_watchtower_reaction(self, player, gained_card)
        if decision not in {"trash", "topdeck"}:
            return

        if not self._remove_gained_card_from_zones(player, gained_card, target=player.deck if decision == "topdeck" else None):
            return

        if decision == "trash":
            self.trash_card(player, gained_card)
        else:
            self._cover_gained_deck_top(player, gained_card)
            player.deck.append(gained_card)

    def _handle_royal_seal_reaction(self, player: PlayerState, gained_card: Card, *, active_at_gain=False) -> None:
        """Allow Royal Seal to topdeck newly gained cards."""

        if not active_at_gain and not any(card.name == "Royal Seal" for card in player.in_play):
            return

        if not player.ai.should_topdeck_with_royal_seal(self, player, gained_card):
            return

        if self._remove_gained_card_from_zones(player, gained_card, target=player.deck):
            self._cover_gained_deck_top(player, gained_card)
            player.deck.append(gained_card)

    def _remove_gained_card_from_zones(self, player: PlayerState, card: Card, *, target=None) -> bool:
        """Remove a gain only from its still-available original destination."""

        destinations = getattr(self, "_gain_destinations", {})
        if card in destinations:
            origin = destinations[card]
            if not self.gain_is_movable(player, card):
                destinations[card] = None
                return False
            origin.remove(card)
            if target is not origin:
                destinations[card] = None
            return True
        for zone in (player.discard, player.deck, player.hand):
            if card in zone:
                zone.remove(card)
                if target is not zone:
                    destinations[card] = None
                return True
        return False

    def notify_invest(self, card_name: str, investing_player: PlayerState) -> None:
        """Notify players that an Invest event occurred for ``card_name``."""

        self._trigger_invest_draw(card_name, investing_player)

    def _handle_fools_gold_reactions(self, gainer: PlayerState, gained_card: Card) -> None:
        """Handle Fool's Gold reactions when a Province is gained."""

        if gained_card.name != "Province":
            return

        from ..cards.registry import get_card

        for other in self.players:
            if other is gainer:
                continue

            while True:
                fools_golds = [card for card in other.hand if card.name == "Fool's Gold"]
                if not fools_golds:
                    break
                if self.supply.get("Gold", 0) <= 0:
                    return
                if not self._should_trash_fools_gold(other):
                    break

                card = fools_golds[0]
                other.hand.remove(card)
                self.trash_card(other, card)
                self.supply["Gold"] -= 1
                self.gain_card(other, get_card("Gold"), to_deck=True)

    def _should_trash_fools_gold(self, player: PlayerState) -> bool:
        """Ask the owner's AI whether to react with a Fool's Gold in hand."""

        return bool(player.ai.should_trash_fools_gold_for_gold(self, player))

    def game_uses_shaman(self) -> bool:
        """True when Shaman is part of this game (its setup rule applies).

        The authoritative source is the setup-time latch ``_shaman_seen``,
        mirroring ``charlatan_curse_active``: once Shaman was in the Supply
        or the Black Market deck at setup the rule applies all game, even
        after the only copy is bought out of the Black Market deck (which
        drops its name from ``black_market_deck``). The live checks are a
        backstop for code paths that skipped ``setup_supply``.
        """
        if getattr(self, "_shaman_seen", False):
            return True
        if "Shaman" in self.supply or "Shaman" in self.black_market_deck:
            self._shaman_seen = True
            return True
        return False

    def _handle_shaman_start_of_turn(self, player: PlayerState) -> None:
        """Plunder Shaman: at the start of your turn, gain a card from the
        trash costing up to $6.

        This is a game-wide setup rule, active from the first turn for every
        player whether or not anyone owns a Shaman. The gain is mandatory
        when an eligible card exists; the player only chooses which one.
        """

        if not self.game_uses_shaman():
            return
        candidates = [
            c
            for c in self.trash
            if c.cost.potions == 0
            and c.cost.debt == 0
            and self.get_card_cost(player, c) <= 6
        ]
        if not candidates:
            return
        # Stub AIs in tests may predate this hook; fall back to the default.
        chooser = getattr(player.ai, "choose_card_to_gain_from_trash_with_shaman", None)
        pick = chooser(self, player, list(candidates)) if chooser else None
        if pick is None or pick not in candidates:
            pick = max(
                candidates,
                key=lambda c: (
                    c.name != "Curse",
                    not (c.is_victory and not self.is_action(c) and c.cost.coins <= 2),
                    c.cost.coins,
                    c.name,
                ),
            )
        self.trash.remove(pick)
        self.log_callback(
            ("action", player.ai.name, f"gains {pick} from the trash (Shaman)", {})
        )
        gained = self.gain_card(player, pick, from_supply=False)
        if gained is not pick and not getattr(pick, "returned_to_supply", False):
            # Preserve the source for a replacement that did not return it.
            # Normal Trader/Changeling returns mark the physical card, so it
            # must not also be restored to the trash here.
            self.trash.append(pick)

    def _maybe_play_guard_dogs(self, player: PlayerState) -> None:
        guard_dogs = [card for card in list(player.hand) if card.name == "Guard Dog"]
        for card in guard_dogs:
            if card not in player.hand:
                continue
            if not player.ai.should_play_guard_dog(self, player, card):
                continue
            if not self.play_action_from_hand_indirectly(player, card):
                break

    def _trigger_haggler_bonus(self, player: PlayerState, bought_card: Card) -> None:
        """Resolve Haggler gains after ``bought_card`` is purchased."""

        haggler_count = sum(1 for card in player.in_play if card.name == "Haggler")
        if haggler_count == 0:
            return

        for _ in range(haggler_count):
            options: list[Card] = []
            for _name, card, _count in self._iter_gainable_supply_cards():
                if (
                    self.get_card_cost(player, card) < self.get_card_cost(player, bought_card)
                    and card.cost.potions <= bought_card.cost.potions
                    and card.cost.debt <= bought_card.cost.debt
                    and not card.is_victory
                ):
                    options.append(card)

            if not options:
                break

            from ..cards.gain_decisions import choose_free_gain

            choice = choose_free_gain(self, player, options, "Haggler")
            if choice is not None:
                self.gain_from_supply(player, choice.name)

    def _track_action_gain(self, player: PlayerState, card: Card, *, number=None, sources=None, claimed=False) -> None:
        if not self.is_action(card):
            return

        if number is None:
            player.actions_gained_this_turn += 1
            number = player.actions_gained_this_turn
        active = player.in_play if sources is None else sources
        if (
            number == 3
            and (claimed or not player.cauldron_triggered)
            and any(card_in_play.name == "Cauldron" for card_in_play in active)
        ):
            player.cauldron_triggered = True

            cauldron_card = next(
                (c for c in active if c.name == "Cauldron"),
                None,
            )

            self.log_callback(
                (
                    "action",
                    player.ai.name,
                    "Cauldron triggers (3rd Action gained)",
                    {},
                )
            )

            def curse_target(target):
                if self.supply.get("Curse", 0) <= 0:
                    return
                self.give_curse_to_player(target)
                target_name = (
                    self.logger.format_player_name(target.ai.name)
                    if self.logger
                    else target.ai.name
                )
                self.log_callback(
                    (
                        "action",
                        player.ai.name,
                        f"Cauldron gives curse to {target_name}",
                        {"curses_remaining": self.supply.get("Curse", 0)},
                    )
                )

            for other in self.players:
                if other is player:
                    continue
                self.attack_player(
                    other,
                    curse_target,
                    attacker=player,
                    attack_card=cauldron_card,
                )

    def player_has_shield(self, player: PlayerState) -> bool:
        """Check if the player has a Shield card in hand."""
        return any(card.name == "Shield" for card in player.hand)

    def attack_player(
        self,
        target: PlayerState,
        attack_fn,
        *,
        attacker: PlayerState = None,
        attack_card: Card = None,
    ) -> None:
        """Apply an attack to a player unless blocked by reactions."""
        self._maybe_play_guard_dogs(target)
        if attacker is None:
            attacker = self.current_player
        # Some Reactions modify the target's hand before the attack hits
        # (Diplomat, Secret Chamber). They don't block the attack itself.
        self._maybe_react_diplomat(target)
        self._maybe_react_secret_chamber(target)
        if attacker is not target:
            for card in list(target.hand):
                if card.name == "Beggar" and card in target.hand:
                    card.react_before_attack(self, target, attacker, attack_card)
        if self._player_blocks_attack(target, attacker, attack_card):
            return

        attack_fn(target)

    def _maybe_react_diplomat(self, player: PlayerState) -> None:
        """Resolve Diplomat reactions: with hand of 5+, draw 2 then discard 3.

        The Reaction is legal to reveal repeatedly while the hand still
        has 5+ cards and a Diplomat in it (including re-revealing the
        same copy). We loop until the AI declines, the hand drops
        below 5, or no Diplomat is available — with a hard safety cap
        to prevent any pathological infinite loop.
        """
        max_reveals = 32  # safety bound; well above any realistic deck.
        for _ in range(max_reveals):
            if not any(card.name == "Diplomat" for card in player.hand):
                return
            if len(player.hand) < 5:
                return
            if not player.ai.should_reveal_diplomat(self, player):
                return

            self.log_callback(
                ("action", player.ai.name, "reveals Diplomat to react", {})
            )
            self.draw_cards(player, 2)
            # Now discard 3 chosen cards.
            discards = player.ai.choose_cards_to_discard(
                self, player, list(player.hand), 3, reason="diplomat"
            )
            actually_discarded: list[Card] = []
            for card in discards[:3]:
                if card in player.hand:
                    player.hand.remove(card)
                    self.discard_card(player, card)
                    actually_discarded.append(card)
            # If the AI returned fewer than 3 picks, fall back to forcing
            # discards (the rule text says "discard 3").
            while len(actually_discarded) < 3 and player.hand:
                fallback = min(player.hand, key=lambda c: (c.cost.coins, c.name))
                player.hand.remove(fallback)
                self.discard_card(player, fallback)
                actually_discarded.append(fallback)

    def _maybe_react_secret_chamber(self, player: PlayerState) -> None:
        """Resolve Secret Chamber reactions: +2 cards, then put 2 onto deck.

        The Reaction can be revealed multiple times for one Attack
        trigger (and may interleave with other Reactions drawn during
        resolution). Loop until the AI declines or no Secret Chamber
        remains in hand, with a safety cap.
        """
        max_reveals = 32  # safety bound.
        reveal_count = 0
        for _ in range(max_reveals):
            if not any(card.name == "Secret Chamber" for card in player.hand):
                return
            try:
                want_reveal = player.ai.should_discard_secret_chamber(
                    self, player, reveal_count=reveal_count
                )
            except TypeError:
                # Older AI overrides may not accept reveal_count.
                want_reveal = player.ai.should_discard_secret_chamber(self, player)
            if not want_reveal:
                return
            reveal_count += 1

            self.log_callback(
                ("action", player.ai.name, "reveals Secret Chamber to react", {})
            )
            self.draw_cards(player, 2)
            if not player.hand:
                return
            topdeck_picks = player.ai.choose_secret_chamber_topdeck(
                self, player, list(player.hand)
            )
            placed = 0
            for card in topdeck_picks:
                if placed >= 2:
                    break
                if card in player.hand:
                    player.hand.remove(card)
                    player.deck.append(card)
                    placed += 1
            # If AI didn't pick enough, top-deck cheapest cards.
            while placed < 2 and player.hand:
                fallback = min(player.hand, key=lambda c: (c.cost.coins, c.name))
                player.hand.remove(fallback)
                player.deck.append(fallback)
                placed += 1

    def _player_blocks_attack(
        self,
        player: PlayerState,
        attacker: PlayerState = None,
        attack_card: Card = None,
    ) -> bool:
        if self.player_has_shield(player):
            self.log_callback(("action", player.ai.name, "reveals Shield to block the attack", {}))
            return True

        if any(card.name == "Lighthouse" for card in player.duration):
            self.log_callback(("action", player.ai.name, "is protected by Lighthouse", {}))
            return True

        if any(card.name == "Guardian" for card in player.duration):
            self.log_callback(("action", player.ai.name, "is protected by Guardian", {}))
            return True
        # Adventures: Champion in play (in duration) makes its owner immune to
        # opposing Attacks.
        if any(card.name == "Champion" for card in player.duration):
            return True

        # Generic Reaction-card dispatch: any Reaction card in hand may
        # provide a `react_to_attack` override that returns True to block.
        # Iterate over a snapshot — react_to_attack must not mutate the hand
        # mid-iteration in the default implementations.
        for card in list(player.hand):
            if not card.is_reaction:
                continue
            if card.react_to_attack(self, player, attacker, attack_card):
                return True

        # Cornucopia: Young Witch may be blocked by revealing the Bane card.
        # The Bane is any (non-Reaction) card the Bane pile designates; only
        # blocks Young Witch attacks (not other attacks).
        if (
            attack_card is not None
            and attack_card.name == "Young Witch"
            and self.bane_card_name
        ):
            for card in player.hand:
                if card.name == self.bane_card_name:
                    if player.ai.should_reveal_bane(self, player):
                        self.reveal_card(player, card)
                        self.log_callback(
                            (
                                "action",
                                player.ai.name,
                                f"reveals {card.name} (Bane) to block Young Witch",
                                {
                                    "attacker": attacker.ai.name if attacker else None,
                                },
                            )
                        )
                        return True
                    break

        return False

    def trash_card(self, player: PlayerState, card: Card) -> None:
        """Move a card to the trash and trigger related effects."""
        if getattr(card, "permanent_set_aside", False):
            return
        # A Frog-marked card that leaves play (Procession trashes it) is no
        # longer "this" Frog play: if the same instance is regained and
        # replayed this turn (Lurker + Innovation) cleanup must not topdeck it.
        if hasattr(card, "_frog_topdeck"):
            card._frog_topdeck = None
        self.trash.append(card)
        self._resolve_trash_effects(player, card)

    def trash_cards_together(self, player, cards):
        for card in cards:
            card._frog_topdeck = None
            self.trash.append(card)
        for card in cards:
            self._resolve_trash_effects(player, card)

    def _resolve_trash_effects(self, player, card):
        card.on_trash(self, player)

        # Resolve project triggers for trashing
        for project in player.projects:
            if hasattr(project, "on_trash"):
                project.on_trash(self, player, card)

        # Empires Landmarks (Tomb).
        for landmark in self.landmarks:
            landmark.on_trash(self, player, card)

        # Renaissance Priest: +$2 for each Priest played this turn.
        priest_count = getattr(player, "priest_played_this_turn", 0)
        if priest_count and player is self.turn_player:
            player.coins += 2 * priest_count

        # Goatherd counts trashes on the owner's actual turn.
        if player is self.turn_player:
            player.cards_trashed_this_turn = getattr(player, "cards_trashed_this_turn", 0) + 1

        # Plunder Pious trait.
        self._handle_pious_trash(player, card)

        self._handle_market_square_reaction(player, card)

    def _handle_hovel_reaction(self, player: PlayerState) -> None:
        """Offer Hovels in hand the chance to trash themselves on Victory buys."""
        while True:
            hovels = [card for card in player.hand if card.name == "Hovel"]
            if not hovels:
                return
            if not player.ai.should_trash_hovel_on_victory(self, player):
                return
            hovel = hovels[0]
            player.hand.remove(hovel)
            self.trash_card(player, hovel)

    def _handle_pious_trash(self, trasher: PlayerState, trashed_card: Card) -> None:
        if getattr(self, "_pious_processing", False):
            return
        pious_pile = self.trait_piles.get("Pious")
        if not pious_pile:
            return
        self._pious_processing = True
        try:
            card = self.take_top_supply_card(pious_pile)
            if card is not None:
                self.trash_card(trasher, card)
        finally:
            self._pious_processing = False

    def _handle_market_square_reaction(self, player: PlayerState, trashed_card: Card) -> None:
        """Offer Market Square reactions for any card the player just trashed."""

        from ..cards.registry import get_card

        while True:
            squares = [card for card in player.hand if card.name == "Market Square"]
            if not squares:
                return
            if self.supply.get("Gold", 0) <= 0:
                return
            if not player.ai.should_react_with_market_square(self, player, trashed_card):
                return

            square = squares[0]
            player.hand.remove(square)
            self.discard_card(player, square)
            self.supply["Gold"] -= 1
            self.gain_card(player, get_card("Gold"))

    def _handle_cargo_ship_gain(self, player: PlayerState, gained_card: Card, in_play_at_gain) -> None:
        """Resolve active physical or virtual Cargo Ship gain instructions."""
        for card in in_play_at_gain:
            if hasattr(card, "on_cargo_ship_gain"):
                if card.on_cargo_ship_gain(self, player, gained_card):
                    owner = getattr(card, "virtual_supply_owner", None)
                    if owner is not None:
                        targets = getattr(owner, "duration_targets", [])
                        if card not in targets:
                            targets.append(card)
                        owner.duration_targets = targets
                    break

    def _handle_opponent_gain_hooks(self, gainer: PlayerState, gained_card: Card) -> None:
        """Resolve project / duration / hand-reaction hooks that trigger when
        another player gains a card.
        """
        for player in self.players:
            if player is gainer:
                continue
            for project in player.projects:
                if hasattr(project, "on_opponent_gain"):
                    project.on_opponent_gain(self, player, gained_card)
            # Duration cards (Monkey, Blockade) can react to opponent gains.
            blockades_seen = set()
            for card in list(player.duration):
                if card.name == "Blockade":
                    if card in blockades_seen:
                        continue
                    blockades_seen.add(card)
                if hasattr(card, "on_opponent_gain"):
                    card.on_opponent_gain(self, player, gainer, gained_card)
            # Menagerie: Black Cat and Falconer (in-hand reactions to opponent gains)
            for card in list(player.hand):
                if hasattr(card, "on_opponent_gain"):
                    card.on_opponent_gain(self, player, gainer, gained_card)

    def _handle_secluded_shrine_gain(self, player: PlayerState, gained_card: Card) -> None:
        """Plunder Secluded Shrine: the owner's next Treasure gain trashes up
        to 2 cards from their hand. Each armed Shrine fires once."""
        # Live type check: Charlatan makes Curse a Treasure for the whole game.
        if not self.is_treasure(gained_card):
            return
        for card in list(player.duration):
            if card.name == "Secluded Shrine" and getattr(card, "shrine_armed", False):
                card.on_owner_gains_treasure(self, player)

    def _handle_falconer_reactions(self, gainer: PlayerState, gained_card: Card) -> None:
        """Menagerie Falconer: when ANY player gains a card with 2 or more
        types, each player may play a Falconer from their hand. The turn
        player reacts first, then the others in turn order. Each Falconer in
        hand reacts separately (a played Falconer can gain a 2-type card and
        trigger the next one)."""
        if self.live_type_count(gained_card) < 2:
            return
        if not self.players:
            return
        # The turn player reacts first even when this gain happened inside
        # another player's off-turn Falconer play (Falconer -> Trail chains).
        start = self.players.index(self.turn_player)
        order = self.players[start:] + self.players[:start]
        for player in order:
            while True:
                falconers = [c for c in player.hand if c.name == "Falconer"]
                if not falconers:
                    break
                if not player.ai.should_play_falconer(self, player, gainer, gained_card):
                    break
                falconer = falconers[0]
                if not self._play_falconer_reaction(player, gainer, gained_card, falconer, approved=True):
                    break

    def _play_falconer_reaction(self, player, gainer, gained_card, falconer, *, approved=False):
        """Play one physical reaction, reserving Daimyo before nested gains."""
        if falconer not in player.hand:
            return False
        if not approved and not player.ai.should_play_falconer(self, player, gainer, gained_card):
            return False
        return self.play_action_from_hand_indirectly(player, falconer)

    def _handle_menagerie_gain_reactions(
        self, player: PlayerState, gained_card: Card
    ) -> None:
        """Sleigh / Sheepdog reactions in the gainer's own hand."""
        from .gain_effects import GainEvent

        GainEvent(self, player, gained_card).resolve()

    def _maybe_kiln_gain(self, player: PlayerState, played_card: Card) -> None:
        """Menagerie Kiln: gain a copy of the next card the player plays.

        Triggers once per pending Kiln charge per card play. The "next card
        played" timing means the charge is consumed on the very next eligible
        play even if no copy can actually be gained (empty/non-supply pile),
        so that Kiln does not silently carry over to a later play.
        """
        pending = getattr(player, "kiln_pending", 0)
        if pending <= 0:
            return
        # Reserve every pending trigger for this play before any gain
        # reaction or card instructions can initiate a nested play. A second
        # Kiln can be copied too; its own new charge is armed afterwards.
        player.kiln_pending = 0
        from ..cards.registry import get_card

        for _ in range(pending):
            if self.supply.get(played_card.name, 0) <= 0:
                break
            if not player.ai.should_gain_copy_with_kiln(self, player, played_card):
                continue
            try:
                copy = get_card(played_card.name)
            except ValueError:
                break
            self.supply[played_card.name] -= 1
            self.gain_card(player, copy)

    def _handle_livery_gain(self, player: PlayerState, gained_card: Card, in_play_at_gain, *, qualified=False) -> None:
        """Each Livery in play: gain a Horse when a card costing $4+ is gained."""
        if gained_card.name == "Horse":
            return
        if not qualified and self.get_card_cost(player, gained_card) < 4:
            return
        livery_count = sum(1 for c in in_play_at_gain if c.name == "Livery")
        if livery_count <= 0:
            return
        from ..cards.registry import get_card

        for _ in range(livery_count):
            if self.supply.get("Horse", 0) <= 0:
                break
            self.supply["Horse"] -= 1
            self.gain_card(player, get_card("Horse"))

    def _maybe_corsair_trash(self, treasure_player: PlayerState, treasure_card: Card) -> bool:
        """Let any opposing Corsair trash the first Silver/Gold of the turn."""
        if treasure_card.name not in {"Silver", "Gold"}:
            return False
        if getattr(treasure_player, "corsair_trashed_this_turn", False):
            return False

        for other in self.players:
            if other is treasure_player:
                continue
            for card in list(other.duration):
                if card.name == "Corsair" and hasattr(card, "react_to_treasure_played"):
                    if card.react_to_treasure_played(self, treasure_player, treasure_card):
                        return True
        return False

    def _apply_tax_tokens(self, buyer: PlayerState, card_name: str) -> None:
        """Empires Tax: buyer takes any debt tokens from the pile, then the pile resets."""
        if not self.tax_tokens:
            return
        card_name = self.supply_pile_key(card_name)
        tokens = self.tax_tokens.get(card_name, 0)
        if tokens > 0:
            buyer.debt += tokens
            self.tax_tokens[card_name] = 0

    def _setup_nocturne_extras(self, kingdom_cards: list[Card]) -> None:
        """Add non-supply piles needed by Nocturne kingdom cards.

        Most Nocturne extras (Spirits, Wish, Bat) live in supply piles even
        though they are not buyable. Necromancer is special: the three
        Zombies (``Zombie Apprentice``, ``Zombie Mason``, ``Zombie Spy``)
        start in the trash so Necromancer has legal targets from turn 1.
        Cards may opt into the trash setup by listing names in
        ``nocturne_trash_piles``; otherwise ``nocturne_piles`` entries go
        to the supply as non-buyable piles.
        """

        from ..cards.registry import get_card as _get_card

        for card in kingdom_cards:
            trash_extras: dict[str, int] = getattr(card, "nocturne_trash_piles", {})
            for name, count in trash_extras.items():
                for _ in range(count):
                    self.trash.append(_get_card(name))
            extras: dict[str, int] = getattr(card, "nocturne_piles", {})
            for name, count in extras.items():
                if name not in self.supply:
                    self.supply[name] = count
                self.non_supply_pile_names.add(name)
        needs_boons = any(getattr(c, "uses_boons", False) for c in kingdom_cards)
        if needs_boons and "Will-o'-Wisp" not in self.supply:
            try:
                wisp = get_card("Will-o'-Wisp")
                self.supply["Will-o'-Wisp"] = wisp.starting_supply(self)
                self.non_supply_pile_names.add("Will-o'-Wisp")
            except ValueError:
                pass
    def _apply_adventures_attack_on_buy(
        self, buyer: PlayerState, bought_card: Card
    ) -> None:
        """Adventures Haunted Woods / Swamp Hag triggers on opponent buys."""
        if getattr(buyer, "haunted_woods_attacks", 0) > 0 and buyer.hand:
            ordered = buyer.ai.order_cards_for_topdeck(
                self, buyer, list(buyer.hand)
            )
            buyer.hand = []
            for card in ordered:
                buyer.deck.append(card)
        if getattr(buyer, "swamp_hag_attacks", 0) > 0:
            for _ in range(buyer.swamp_hag_attacks):
                if self.supply.get("Curse", 0) <= 0:
                    break
                self.give_curse_to_player(buyer)

    def _apply_embargo_tokens(self, buyer: PlayerState, card_name: str) -> None:
        """Give the buyer a Curse for each Embargo token on the bought pile."""
        from ..cards.registry import get_card

        if not self.embargo_tokens:
            return
        card_name = self.supply_pile_key(card_name)
        tokens = self.embargo_tokens.get(card_name, 0)
        for _ in range(tokens):
            if self.supply.get("Curse", 0) <= 0:
                break
            self.supply["Curse"] -= 1
            self.gain_card(buyer, get_card("Curse"))

    def take_artifact(self, player: PlayerState, name: str) -> None:
        """Transfer the named Artifact to ``player``.

        No-op if the Artifact isn't in the game. Already-held by this
        player → still calls ``on_take`` for symmetry. Held by someone
        else → previous holder's ``on_lose`` fires first.
        """

        artifact = self.artifacts.get(name)
        if artifact is None:
            return
        previous = artifact.holder
        if previous is player:
            return
        if previous is not None:
            artifact.on_lose(self, previous)
        artifact.holder = player
        artifact.on_take(self, player)
        self.log_callback(
            ("action", player.ai.name, f"takes the {name}", {"artifact": name})
        )

    def _update_final_metrics(self):
        """Update final game metrics including victory points."""
        if not self.logger:
            return

        # Calculate and store final victory points for each player
        for player in self.players:
            vp = player.get_victory_points(self)
            self.logger.current_metrics.victory_points[player.ai.name] = vp

    # ------------------------------------------------------------------
    # Adventures: Tavern mat / Reserve helpers
    # ------------------------------------------------------------------

    def set_aside_on_tavern(self, player: PlayerState, card: Card) -> None:
        """Move ``card`` from in_play to ``player.tavern_mat`` after on_play.

        The Reserve cards' ``play_effect`` should call this AFTER doing
        any "when you play this" effects — the card is removed from in_play
        and stored on the mat to be called later.
        """
        if card in player.in_play:
            player.in_play.remove(card)
            player.tavern_mat.append(card)

    def call_from_tavern(self, player: PlayerState, card: Card) -> None:
        """Move ``card`` from the tavern mat to discard (the call has resolved)."""
        if card in player.tavern_mat:
            player.tavern_mat.remove(card)
            player.discard.append(card)

    def _call_tavern_triggers(
        self,
        player: PlayerState,
        trigger: str,
        *args,
        **kwargs,
    ) -> None:
        """Iterate the player's Tavern mat and offer each Reserve card the
        chance to be called for the given trigger."""
        if not player.tavern_mat:
            return
        # Snapshot — calls remove cards from the mat.
        for card in list(player.tavern_mat):
            if card not in player.tavern_mat:
                continue
            card.on_call_from_tavern(self, player, trigger, *args, **kwargs)

    def play_inherited_action(self, player: PlayerState, estate: Card) -> None:
        """An Estate plays its owner's physical target without moving it.

        Both plays retain their own name, type and observers. Pending instructions
        hold the Estate in play, including Durations played by a multiplier target.
        """
        if not self.is_inherited_estate(player, estate):
            return
        target = player.inherited_action
        if target is None and player.inherited_action_name:
            # Support programmatically configured games as well as event purchases.
            target = player.inherited_action = get_card(player.inherited_action_name)
        if target is None:
            return
        target.permanent_set_aside = True
        from .inheritance import InheritedPlay

        play = InheritedPlay(player, estate, target)
        before = play.snapshot()
        previous_targets = getattr(target, "duration_targets", [])
        target.duration_targets = []
        try:
            self.play_action_indirectly(player, target, inheritance_play=play)
        finally:
            play.record(before)
            target.duration_targets = previous_targets
            estate.duration_targets = getattr(estate, "duration_targets", []) + [play]
            play.waiting = getattr(target, "waiting_for_gain", False)
            play.waiting_turn = getattr(target, "_gain_turn", None)
            if play.waiting:
                player.virtual_gain_effects.append(play)

    # ------------------------------------------------------------------
    # Adventures: Pile tokens (Lost Arts / Training / Pathfinding / Seaway /
    # Ferry / Plan etc.)
    # ------------------------------------------------------------------

    def add_pile_token(
        self, player: PlayerState, pile_name: str, token_kind: str
    ) -> None:
        """Place ``token_kind`` on ``pile_name`` for ``player``."""
        idx = self.players.index(player)
        key = (idx, self.supply_pile_key(pile_name))
        self.pile_tokens.setdefault(key, set()).add(token_kind)

    def remove_pile_token(
        self, player: PlayerState, pile_name: str, token_kind: str
    ) -> None:
        idx = self.players.index(player)
        key = (idx, self.supply_pile_key(pile_name))
        if key in self.pile_tokens and token_kind in self.pile_tokens[key]:
            self.pile_tokens[key].discard(token_kind)
            if not self.pile_tokens[key]:
                del self.pile_tokens[key]

    def has_pile_token(
        self, player: PlayerState, pile_name: str, token_kind: str
    ) -> bool:
        if not self.pile_tokens:
            return False
        idx = self.players.index(player)
        return token_kind in self.pile_tokens.get((idx, self.supply_pile_key(pile_name)), set())

    def player_token_pile(
        self, player: PlayerState, token_kind: str
    ) -> str | None:
        """Return the pile name where ``player`` has placed ``token_kind``, if any."""
        idx = self.players.index(player)
        for (p_idx, pile), tokens in self.pile_tokens.items():
            if p_idx == idx and token_kind in tokens:
                return pile
        return None

    def move_player_token(
        self, player: PlayerState, token_kind: str, new_pile: str
    ) -> None:
        """Move ``player``'s ``token_kind`` to ``new_pile`` (Adventures: each
        player has only one of each token, so placing it removes any prior
        placement).
        """
        new_pile = self.supply_pile_key(new_pile)
        existing = self.player_token_pile(player, token_kind)
        if existing == new_pile:
            return
        if existing is not None:
            self.remove_pile_token(player, existing, token_kind)
        self.add_pile_token(player, new_pile, token_kind)

    def _apply_external_play_bonuses(
        self, player: PlayerState, card: Card, *, champions: int | None = None
    ) -> None:
        """Per-play bonuses that come from outside the card's own text and
        therefore apply whether the card's instructions or a Way's ran:
        Adventures pile tokens (Lost Arts / Pathfinding / Seaway / Training)
        and Champion's +1 Action per Action play.
        """
        self._apply_pile_token_play_bonuses(player, card)
        if champions is None:
            champions = player.champions_in_play
        if champions and self.is_action(card) and not player.ignore_action_bonuses:
            player.actions += champions

    def _apply_pile_token_play_bonuses(
        self, player: PlayerState, card: Card
    ) -> None:
        """Apply the Adventures token bonuses when ``card`` is played.

        Tokens "+1 Card", "+1 Action", "+1 Buy", and "+$1" provide the matching
        bonus when their pile's card is played.
        """
        if not self.pile_tokens:
            return
        idx = self.players.index(player)
        tokens = self.pile_tokens.get((idx, self.supply_pile_key(card.name)))
        if not tokens:
            return
        if "+1 Action" in tokens:
            player.actions += 1
        if "+1 Buy" in tokens:
            player.buys += 1
        if "+$1" in tokens:
            player.coins += 1
        if "+1 Card" in tokens:
            self.draw_cards(player, 1)
