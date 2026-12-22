from dataclasses import dataclass
from enum import Enum


@dataclass
class CardCost:
    coins: int = 0
    potions: int = 0
    debt: int = 0

    def comparison_tuple(self) -> tuple[int, int, int]:
        """Return a tuple representation for comparing card costs."""
        return (self.coins, self.potions, self.debt)


@dataclass
class CardStats:
    actions: int = 0
    cards: int = 0
    coins: int = 0
    buys: int = 0
    vp: int = 0
    potions: int = 0


class CardType(Enum):
    ACTION = "action"
    TREASURE = "treasure"
    VICTORY = "victory"
    CURSE = "curse"
    ATTACK = "attack"
    REACTION = "reaction"
    DURATION = "duration"
    COMMAND = "command"
    SHADOW = "shadow"
    OMEN = "omen"
    RUINS = "ruins"
    KNIGHT = "knight"
    LOOTER = "looter"
    CASTLE = "castle"
    NIGHT = "night"
    SPIRIT = "spirit"
    HEIRLOOM = "heirloom"
    FATE = "fate"
    DOOM = "doom"
    ZOMBIE = "zombie"
    LIAISON = "liaison"
    AUGUR = "augur"
    CLASH = "clash"
    FORT = "fort"
    ODYSSEY = "odyssey"
    TOWNSFOLK = "townsfolk"
    WIZARD = "wizard"
    RESERVE = "reserve"
    TRAVELLER = "traveller"
    GATHERING = "gathering"
    LOOT = "loot"
    PRIZE = "prize"
    REWARD = "reward"
    SHELTER = "shelter"


class Card:
    # Printed "gained to ... instead of discard" placement, before gain effects.
    default_gain_destination = "discard"

    def __init__(
        self, name: str, cost: CardCost, stats: CardStats, types: list[CardType]
    ):
        self.name = name
        self.cost = cost
        self.stats = stats
        self.types = types
        self.duration_persistent = False
        # Nocturne: heirloom name (subclasses set this); when this card is in
        # the kingdom one starting Copper is replaced with this Heirloom.
        if not hasattr(self, "heirloom"):
            self.heirloom: str | None = None

        # Debug validation
        if not isinstance(types, list):
            raise ValueError(
                f"Card {name} initialized with types that's not a list: {types}"
            )
        for t in types:
            if not isinstance(t, CardType):
                raise ValueError(f"Card {name} initialized with invalid type: {t}")

    @property
    def is_action(self) -> bool:
        return CardType.ACTION in self.types

    @property
    def is_treasure(self) -> bool:
        return CardType.TREASURE in self.types

    @property
    def is_victory(self) -> bool:
        return CardType.VICTORY in self.types

    @property
    def is_attack(self) -> bool:
        return CardType.ATTACK in self.types

    @property
    def is_reaction(self) -> bool:
        return CardType.REACTION in self.types

    @property
    def is_duration(self) -> bool:
        return CardType.DURATION in self.types

    @property
    def is_command(self) -> bool:
        return CardType.COMMAND in self.types

    @property
    def is_shadow(self) -> bool:
        return CardType.SHADOW in self.types

    @property
    def is_omen(self) -> bool:
        return CardType.OMEN in self.types

    @property
    def is_ruins(self) -> bool:
        return CardType.RUINS in self.types

    @property
    def is_knight(self) -> bool:
        return CardType.KNIGHT in self.types

    @property
    def is_looter(self) -> bool:
        return CardType.LOOTER in self.types

    @property
    def is_castle(self) -> bool:
        return CardType.CASTLE in self.types

    @property
    def is_night(self) -> bool:
        return CardType.NIGHT in self.types

    @property
    def is_spirit(self) -> bool:
        return CardType.SPIRIT in self.types

    @property
    def is_fate(self) -> bool:
        return CardType.FATE in self.types

    @property
    def is_doom(self) -> bool:
        return CardType.DOOM in self.types

    @property
    def is_zombie(self) -> bool:
        return CardType.ZOMBIE in self.types

    @property
    def is_heirloom(self) -> bool:
        return CardType.HEIRLOOM in self.types

    @property
    def is_reserve(self) -> bool:
        return CardType.RESERVE in self.types

    @property
    def is_traveller(self) -> bool:
        return CardType.TRAVELLER in self.types

    @property
    def is_liaison(self) -> bool:
        return CardType.LIAISON in self.types

    def get_victory_points(self, player) -> int:
        """Get victory points this card provides for the given player."""
        return self.stats.vp

    def starting_supply(self, game_state) -> int:
        """Get number of copies of this card in the supply at game start.

        Kingdom Victory piles are 8 in a two-player game and 12 otherwise;
        every other Kingdom pile is 10. Piles with their own rule (Castles,
        Ruins, Knights, Port, the Travellers, ...) override this.
        """

        if self.is_victory:
            return 8 if len(getattr(game_state, "players", ())) <= 2 else 12
        return 10

    def may_be_bought(self, game_state) -> bool:
        """Check if this card can currently be bought."""
        if getattr(game_state, "_is_ferryman_reserved_pile_name", lambda _name: False)(
            self.name
        ):
            return False
        return True

    def may_be_gained(self, game_state) -> bool:
        """Whether this card can be gained from its Supply pile via card
        effects (Workshop, Displace, etc.). Defaults to may_be_bought;
        cards with buy-only restrictions (e.g. Grand Market while a
        Copper is in play) should override to ignore them.
        """
        return self.may_be_bought(game_state)

    def on_play(self, game_state):
        """Execute this card's effects when played."""
        player = game_state.current_player

        # A Way's instruction proxy (Chameleon on the played card, Mouse on
        # the set-aside card) is flagged by GameState._resolve_action_text.
        # Consume the flag here, first thing, so it applies to THIS on_play
        # only: any play this card's own text triggers (Herald, Counterfeit,
        # Storyteller, ...) is a real play and must keep its per-play side
        # effects. Residual limitation: an on_play override that does not
        # call super() (Bauble, Contract style) never reaches this line, so
        # the flag would leak into plays nested under it; no such override
        # plays other cards today.
        way_proxy_run = getattr(game_state, "_way_proxy_play_active", False)
        if way_proxy_run:
            game_state._way_proxy_play_active = False

        # Direct plays (including Night and some start-of-turn effects) may
        # bypass the Action and Treasure helpers. A nested play cannot claim
        # an outer play's Landing Party.
        landings = ()
        if not way_proxy_run and not getattr(player, "played_card_this_turn", False):
            begin = getattr(game_state, "_begin_card_play", None)
            if begin is not None:
                landings = begin(player, self)

        # Only Champions already active when this play began give a bonus.
        champions = player.champions_in_play
        # Rising Sun: "+1 Sun" always appears first on Omens, before any
        # other text. Removing the last Sun token activates the Prophecy in
        # the middle of resolving the Omen (e.g. so Kitsune sees the new
        # rule before its own choices apply).
        if self.is_omen:
            game_state.remove_sun_token(1)

        if player.ignore_action_bonuses:
            added_actions = 0
        else:
            added_actions = self.stats.actions
        player.actions += added_actions
        player.coins += self.stats.coins
        player.potions += self.stats.potions
        player.buys += self.stats.buys

        if self.stats.cards > 0:
            game_state.draw_cards(player, self.stats.cards)

        # Scope pending resources to the actual play. A Way proxy uses the
        # outer played card's bonuses; nested real plays get their own context.
        previous = getattr(game_state, "_pending_play_context", None)
        caller = getattr(game_state, "_decision_play_context", None)
        if caller and caller["player"] is player and (
            caller["card"] is self or way_proxy_run
        ):
            pending = dict(caller)
        elif way_proxy_run:
            pending = None
        else:
            pending = {"player": player, "card": self, "followups": False}
        if pending is not None:
            pending["outer"] = previous
        game_state._pending_play_context = pending
        try:
            self.play_effect(game_state)
        finally:
            game_state._pending_play_context = previous

        # Adventures: pile-token "play" bonuses (+1 Card / +1 Action /
        # +1 Buy / +$1) and Champion's "+1 Action per Action play" trigger
        # on EVERY play of the card, including replays via Throne Room /
        # King's Court / Procession / Crown / Captain / Imp / Conclave /
        # Band of Misfits / Vassal, etc. We fire them inside on_play so any
        # caller that invokes on_play directly gets the bonus, not just the
        # main action-phase loop. (GameState._resolve_action_text applies
        # the same bonuses itself when a Way replaced on_play.) When this
        # on_play is a Way's instruction proxy (``way_proxy_run``, consumed
        # at the top) it is not its own play: the per-play side effects
        # below (external bonuses, Urchin reactions) belong to the card
        # actually played, and the play helper applies them once for that
        # card afterwards.
        apply_external_bonuses = getattr(
            game_state, "_apply_external_play_bonuses", None
        )
        if apply_external_bonuses is not None and not way_proxy_run:
            apply_external_bonuses(player, self, champions=champions)

        # Dark Ages — Urchin reacts to any Attack played while it is in
        # play, including Attacks played indirectly via Throne Room,
        # King's Court, Procession, Band of Misfits, etc. We trigger this
        # at the end of on_play so every Attack play (no matter how it was
        # initiated) is observed exactly once. Not for a Way proxy run: a
        # Mouse following a set-aside Militia's text is not an Attack play.
        if self.is_attack and self.name != "Urchin" and not way_proxy_run:
            urchins = [
                c for c in list(player.in_play) if c.name == "Urchin" and c is not self
            ]
            for urchin in urchins:
                react = getattr(urchin, "react_to_attack_played", None)
                if react is None:
                    continue
                try:
                    react(game_state, player, self)
                except AttributeError:
                    pass

        if landings:
            game_state._finish_landing_parties(player, landings)

    def play_effect(self, game_state):
        """Additional effects when card is played. Override in subclasses."""
        pass

    def on_duration(self, game_state):
        """Handle duration effects that occur at the start of the next turn.
        Override in duration card subclasses."""
        pass

    def on_buy(self, game_state):
        """Effects that happen when card is bought. Override in subclasses."""
        pass

    def may_overpay(self, game_state) -> bool:
        """Whether this card supports the Guilds Overpay mechanic when bought.

        Default False. Override on cards that allow overpay (Doctor, Herald,
        Masterpiece, Stonemason).
        """
        return False

    def on_overpay(
        self, game_state, player, amount: int, gained_card: Card | None = None
    ) -> None:
        """Effects when this card is bought with overpay. Override in
        subclasses.

        ``gained_card`` is the actual instance the player owns after the
        gain — usually identical to ``self``, but may differ when
        :meth:`GameState.gain_card` substitutes a card reclaimed from the
        Exile mat. Cards that need to manipulate the gained instance
        (e.g. Infirmary's "play this card" replays) should use
        ``gained_card`` rather than ``self``.
        """
        pass

    def on_gain(self, game_state, player):
        """Effects that happen when card is gained."""
        bonus = getattr(game_state, "_gain_event_collection_bonus", None)
        bonus = player.collection_played if bonus is None else bonus
        if game_state.is_action(self) and bonus > 0:
            player.vp_tokens += bonus
        if self.cost.coins == 5:
            player.gained_five_this_turn = True

    def on_trash(self, game_state, player):
        """Effects that happen when card is trashed. Override in subclasses."""
        pass

    # Adventures: Travellers expose ``next_traveller`` (a card name) to be
    # exchanged into when the card is discarded from play. Default ``None`` so
    # non-Traveller cards never trigger exchange logic.
    next_traveller: str | None = None

    def on_call_from_tavern(
        self, game_state, player, trigger: str, *args, **kwargs
    ) -> bool:
        """Optional hook for Reserve cards on the Tavern mat.

        Called by the engine on each known trigger ("start_of_turn",
        "action_played", "buy", "gain", "cleanup_start"). If a Reserve
        decides to call itself off the mat, it must invoke
        ``game_state.call_from_tavern(player, self)`` itself (Teacher is
        the exception — it returns to the mat instead). Returning True
        simply signals that the card resolved its trigger; the engine
        does not move the card on its own.
        """
        return False

    def react_to_attack(self, game_state, player, attacker, attack_card) -> bool:
        """React to an incoming attack from another player.

        Override in Reaction cards to optionally block the attack. Return
        True if the attack should be considered fully blocked for this
        player (no further reactions for this attack are processed).

        The default implementation does nothing and returns False.
        """
        return False

    def get_additional_piles(self) -> dict[str, int]:
        """Return additional supply piles required by this card."""
        return {}

    def get_additional_non_supply_piles(self) -> dict[str, int]:
        """Return additional non-Supply piles required by this card.

        These piles live alongside the Supply (so cards can be looked up
        and gained from them via ``state.supply``) but they must NOT
        count toward the three-empty-piles game-end condition. Used by
        Tournament (Prizes), Supplies (Horse), Hermit (Madman), Urchin
        (Mercenary), Marauder / Bandit Camp / Pillage (Spoils), plus
        Nocturne extras registered through the parallel ``nocturne_piles``
        attribute (Bat, Wish, Imp, Ghost, Will-o'-Wisp).
        """
        return {}

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"Card({self.name})"
