"""Tests for the Plunder Events (15 total; Looting tested elsewhere)."""



from dominion.cards.registry import get_card
from dominion.events.registry import get_event
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState


class _NullAI:
    name = "null"

    def __init__(self):
        self.strategy = None

    def choose_action(self, state, choices):
        for c in choices:
            if c is not None:
                return c
        return None

    def choose_treasure(self, *args, **kwargs):
        return None

    def choose_buy(self, *args, **kwargs):
        return None

    def choose_card_to_trash(self, state, choices):
        for c in choices:
            if c is None:
                continue
            if getattr(c, "name", "") in ("Curse", "Estate"):
                return c
        return None

    def should_topdeck_with_insignia(self, *args, **kwargs):
        return False

    def should_topdeck_with_royal_seal(self, *args, **kwargs):
        return False

    def choose_watchtower_reaction(self, *args, **kwargs):
        return None

    def should_react_with_market_square(self, *args, **kwargs):
        return False

    def should_play_guard_dog(self, *args, **kwargs):
        return False

    def should_reveal_moat(self, *args, **kwargs):
        return True


def _make_state(num_players: int = 1) -> GameState:
    state = GameState(players=[])
    state.players = [PlayerState(_NullAI()) for _ in range(num_players)]
    for p in state.players:
        p.initialize()
    state.supply = {
        "Copper": 30,
        "Silver": 30,
        "Gold": 30,
        "Curse": 10,
        "Estate": 8,
        "Duchy": 8,
        "Province": 8,
        "Village": 10,
        "Smithy": 10,
        "Witch": 10,
        "Festival": 10,
        "Market": 10,
        "Wharf": 10,
    }
    return state


def test_all_15_plunder_events_registered():
    plunder_events = {
        "Bury", "Avoid", "Deliver", "Peril", "Rush", "Foray", "Launch",
        "Mirror", "Prepare", "Scrounge", "Maelstrom", "Invasion", "Prosper",
        "Journey", "Looting",
    }
    assert len(plunder_events) == 15
    for name in plunder_events:
        evt = get_event(name)
        assert evt.name == name


def test_bury_moves_card_from_discard_to_bury_mat():
    state = _make_state()
    player = state.current_player
    player.discard = [get_card("Copper"), get_card("Gold")]
    player.deck = []
    bury = get_event("Bury")
    pre_buys = player.buys
    bury.on_buy(state, player)
    assert player.buys == pre_buys + 1
    # The chosen card belongs on the Bury mat, NOT on top of the deck.
    # It only joins the deck on the next shuffle.
    assert player.deck == []
    assert any(c.name == "Gold" for c in player.bury_mat)
    assert all(c.name != "Gold" for c in player.discard)


def test_bury_mat_top_decks_on_next_shuffle():
    state = _make_state()
    player = state.current_player
    player.discard = [get_card("Copper"), get_card("Gold")]
    player.deck = []
    bury = get_event("Bury")
    bury.on_buy(state, player)
    # Refill the discard with junk before the shuffle so the buried card
    # can't just happen to land on top by luck of the shuffle.
    for _ in range(5):
        player.discard.append(get_card("Copper"))
    player.shuffle_discard_into_deck()
    # After the shuffle, the Bury mat is consumed and its cards are on top
    # of the new deck (deck.pop() draws from the end).
    assert player.bury_mat == []
    assert player.deck[-1].name == "Gold"


def test_bury_then_draw_returns_buried_card_first():
    """End-to-end: buy Bury, draw cards (which triggers shuffle), the
    buried card is the first one drawn."""
    state = _make_state()
    player = state.current_player
    player.discard = [get_card("Copper"), get_card("Gold")]
    player.deck = []
    player.hand = []
    bury = get_event("Bury")
    bury.on_buy(state, player)
    # Pad discard so shuffle is non-trivial.
    for _ in range(3):
        player.discard.append(get_card("Copper"))
    player.draw_cards(1)
    assert any(c.name == "Gold" for c in player.hand)


def test_avoid_sets_avoid_pending():
    state = _make_state()
    player = state.current_player
    avoid = get_event("Avoid")
    avoid.on_buy(state, player)
    assert player.avoid_pending == 1


def test_avoid_keeps_three_on_top_at_shuffle():
    state = _make_state()
    player = state.current_player
    avoid = get_event("Avoid")
    avoid.on_buy(state, player)
    player.deck = []
    player.discard = [
        get_card("Copper"),
        get_card("Copper"),
        get_card("Silver"),
        get_card("Gold"),
    ]
    player.shuffle_discard_into_deck()
    # Last 3 of original discard were [Copper, Silver, Gold], topped on deck.
    top_three = [c.name for c in player.deck[-3:]]
    assert "Gold" in top_three
    assert "Silver" in top_three


def test_peril_trashes_action_and_gains_loot():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Witch")]
    pre_discard = len(player.discard)
    peril = get_event("Peril")
    peril.on_buy(state, player)
    assert any(c.name == "Witch" for c in state.trash)
    # Loot in discard.
    assert len(player.discard) > pre_discard


def test_rush_doubles_next_action():
    state = _make_state()
    player = state.current_player
    rush = get_event("Rush")
    rush.on_buy(state, player)
    assert state.rush_pending.get(id(player)) == 1


def test_foray_discards_three_distinct_and_gains_loot():
    state = _make_state()
    player = state.current_player
    player.hand = [
        get_card("Copper"),
        get_card("Silver"),
        get_card("Gold"),
    ]
    pre_discard = len(player.discard)
    foray = get_event("Foray")
    foray.on_buy(state, player)
    # Hand emptied (3 distinct discarded), Loot gained.
    assert len(player.hand) == 0
    # Loot + 3 discarded → discard grew by 4.
    assert len(player.discard) >= pre_discard + 4


def test_launch_gives_card_action_buy_once_per_turn():
    state = _make_state()
    player = state.current_player
    player.deck = [get_card("Copper")]
    launch = get_event("Launch")
    pre_actions = player.actions
    pre_buys = player.buys
    pre_hand = len(player.hand)
    launch.on_buy(state, player)
    assert player.actions == pre_actions + 1
    assert player.buys == pre_buys + 1
    assert len(player.hand) == pre_hand + 1
    # Second time should be blocked.
    assert not launch.may_be_bought(state, player)


def test_mirror_pending_set():
    state = _make_state()
    player = state.current_player
    mirror = get_event("Mirror")
    mirror.on_buy(state, player)
    assert state.mirror_pending.get(id(player)) == 1


def test_mirror_doubles_action_gain():
    state = _make_state()
    player = state.current_player
    state.mirror_pending[id(player)] = 1
    pre_villages = sum(1 for c in player.discard if c.name == "Village")
    state.supply["Village"] -= 1
    state.gain_card(player, get_card("Village"))
    post_villages = sum(1 for c in player.discard if c.name == "Village")
    # Original gain + Mirror gain = 2 villages added to discard.
    assert post_villages >= pre_villages + 2


def test_prepare_sets_aside_and_plays_next_turn():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Silver"), get_card("Gold")]
    prep = get_event("Prepare")
    prep.on_buy(state, player)
    # Cards are now on hasty_set_aside.
    assert len(state.hasty_set_aside.get(id(player), [])) == 2
    # Next turn plays them.
    state._handle_hasty_start_of_turn(player)
    assert sum(1 for c in player.in_play if c.is_treasure) == 2


def test_scrounge_trash_mode_does_not_gain_a_card():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Estate")]
    player.discard = []
    get_event("Scrounge").on_buy(state, player)
    assert any(c.name == "Estate" for c in state.trash)
    assert not player.discard


def test_scrounge_gains_estate_from_trash_then_supply_card():
    state = _make_state()
    player = state.current_player
    player.discard = []
    estate = get_card("Estate")
    state.trash = [estate]
    count = state.supply["Estate"]
    get_event("Scrounge").on_buy(state, player)
    assert estate not in state.trash
    assert estate in player.discard
    assert state.supply["Estate"] == count
    assert len(player.discard) == 2


def test_scrounge_without_trash_estate_never_touches_estate_supply():
    state = _make_state()
    player = state.current_player
    player.hand = []
    count = state.supply["Estate"]
    get_event("Scrounge").on_buy(state, player)
    assert state.supply["Estate"] == count
    assert not state.trash


def test_maelstrom_trashes_three_from_hand_and_attacks():
    state = _make_state(num_players=2)
    me = state.players[0]
    foe = state.players[1]
    state.current_player_index = 0
    me.hand = [get_card("Curse"), get_card("Estate"), get_card("Copper")]
    foe.hand = [get_card("Copper") for _ in range(5)]
    pre_trash = len(state.trash)
    mael = get_event("Maelstrom")
    mael.on_buy(state, me)
    # Three from me trashed.
    assert len(state.trash) >= pre_trash + 3
    # Foe trashed one.
    foe_trashed = any(t.name in {"Copper"} for t in state.trash[pre_trash + 3:])
    assert foe_trashed


def test_invasion_gains_duchy_topdecks_action_and_plays_the_gained_loot():
    state = _make_state()
    player = state.current_player
    player.hand = []
    shield = get_card("Shield")
    state.loot_pile = [shield]
    player.ai.choose_free_gain = lambda s, p, choices, ctx: get_card("Village")
    get_event("Invasion").on_buy(state, player)
    assert player.gained_cards_this_turn == ["Duchy", "Village", "Shield"]
    assert player.deck[-1].name == "Village"
    assert shield in player.in_play and player.coins == 3


def test_prosper_gains_one_loot_then_offers_distinct_treasures_until_pass():
    state = _make_state()
    player = state.current_player
    state.loot_pile = [get_card("Hammer"), get_card("Shield")]
    seen = []

    def choose(s, p, choices, ctx):
        seen.append({card.name for card in choices})
        return get_card("Silver") if len(seen) == 1 else None

    player.ai.choose_free_gain = choose
    get_event("Prosper").on_buy(state, player)
    assert seen == [{"Copper", "Silver", "Gold"}, {"Gold", "Copper"}]
    assert player.gained_cards_this_turn == ["Shield", "Silver"]
    assert len(state.loot_pile) == 1


def test_launch_lockout_clears_at_turn_start():
    """Regression for PR #193 review: launch_used must reset each turn so
    Launch is once-per-turn rather than once-per-game."""
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    player.deck = [get_card("Copper")]
    launch = get_event("Launch")
    launch.on_buy(state, player)
    assert player.launch_used is True
    assert not launch.may_be_bought(state, player)
    # Cycle: end turn (player 0) → next player → back to player 0.
    state.current_player_index = 1
    state.handle_start_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    # After our next turn-start, Launch should be buyable again.
    assert player.launch_used is False
    assert launch.may_be_bought(state, player)


def test_deliver_sets_aside_one_gain_and_returns_to_hand_next_turn():
    """Regression for PR #193 review: Deliver must set aside the next gained
    card (one gain) and return it to hand at start of next turn — it must
    not act as a broad topdeck redirect."""
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    deliver = get_event("Deliver")
    deliver.on_buy(state, player)
    # First gain: Silver should be set aside, not put in deck/discard.
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert any(c.name == "Silver" for c in player.deliver_set_aside)
    assert not any(c.name == "Silver" for c in player.discard)
    assert not any(c.name == "Silver" for c in player.deck)
    # Second gain in same turn must NOT be redirected (only one Deliver buy).
    state.supply["Gold"] -= 1
    state.gain_card(player, get_card("Gold"))
    # Gold should land in discard normally (not on deliver_set_aside, not
    # forced to deck).
    assert any(c.name == "Gold" for c in player.discard)
    assert not any(c.name == "Gold" for c in player.deliver_set_aside)
    # Pending counter consumed.
    assert player.deliver_pending_count == 0
    # Cycle to next turn for player 0.
    state.current_player_index = 1
    state.handle_start_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    # Set-aside Silver returned to hand.
    assert any(c.name == "Silver" for c in player.hand)
    assert player.deliver_set_aside == []


def test_deliver_pending_expires_at_end_of_turn():
    """Regression for PR #206 review (P1): Deliver's "the next card you
    gain THIS TURN" trigger must not leak across the turn boundary. If
    the player buys Deliver and gains nothing that turn, the pending
    counter must be cleared during cleanup so a future turn's first
    gain is unaffected."""
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    deliver = get_event("Deliver")
    deliver.on_buy(state, player)
    assert player.deliver_pending_count == 1
    # End the turn without gaining anything.
    state.handle_cleanup_phase()
    # Pending count must have expired with the turn.
    assert player.deliver_pending_count == 0
    # Cycle to player 0's next turn.
    state.current_player_index = 1
    state.handle_start_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    # First gain on the new turn must NOT be set aside — Deliver expired.
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert not any(c.name == "Silver" for c in player.deliver_set_aside)
    assert any(c.name == "Silver" for c in player.discard)


def test_deliver_consumes_trigger_when_gained_card_trashed_by_watchtower():
    """Regression for PR #206 review (P2): Deliver's trigger fires on
    "the next card you gain this turn" — even if a Watchtower reaction
    trashes that gain (or another effect exiles it) before Deliver gets
    to set it aside, the pending count must still decrement so Deliver
    does not leak onto a later gain in the same turn."""

    trashed_first_only = {"count": 0}

    class _TrashFirstGainAI(_NullAI):
        def choose_watchtower_reaction(self, state, player, card):
            # Only trash the very first gain we're asked about.
            if trashed_first_only["count"] == 0:
                trashed_first_only["count"] += 1
                return "trash"
            return None

    state = _make_state(num_players=2)
    player = state.players[0]
    player.ai = _TrashFirstGainAI()
    state.current_player_index = 0
    state.supply["Watchtower"] = 10
    # Put a Watchtower in hand to react with.
    player.hand.append(get_card("Watchtower"))
    deliver = get_event("Deliver")
    deliver.on_buy(state, player)
    assert player.deliver_pending_count == 1
    # First gain: Watchtower trashes Silver before Deliver sees a movable
    # zone. Deliver still consumes its trigger.
    state.supply["Silver"] -= 1
    silver = get_card("Silver")
    state.gain_card(player, silver)
    assert player.deliver_pending_count == 0, (
        "Deliver must consume its trigger even when the gained card was "
        "trashed by Watchtower"
    )
    assert silver in state.trash
    assert silver not in player.deliver_set_aside
    # A subsequent gain in the same turn must NOT be redirected (Deliver
    # already spent its trigger on the trashed Silver).
    state.supply["Gold"] -= 1
    gold = get_card("Gold")
    state.gain_card(player, gold)
    assert gold not in player.deliver_set_aside
    assert gold not in state.trash
    # Gold should land in the discard normally.
    assert gold in player.discard


def test_journey_costs_4():
    journey = get_event("Journey")
    assert journey.cost.coins == 4


def test_journey_schedules_extra_turn_and_locks_out_for_turn():
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    journey = get_event("Journey")
    assert journey.may_be_bought(state, player)
    journey.on_buy(state, player)
    assert player.journey_used_this_turn is True
    assert player.journey_extra_turn_pending is True
    assert state.extra_turn is True
    # Once-per-turn lockout takes effect immediately.
    assert not journey.may_be_bought(state, player)


def test_journey_keeps_action_cards_in_play_through_cleanup():
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    village = get_card("Village")
    smithy = get_card("Smithy")
    silver = get_card("Silver")
    player.in_play = [village, smithy, silver]
    journey = get_event("Journey")
    journey.on_buy(state, player)
    state.handle_cleanup_phase()
    # Action cards stay in play; Treasures (and other non-Actions) are
    # discarded normally.
    assert village in player.in_play
    assert smithy in player.in_play
    assert silver not in player.in_play
    assert silver in player.discard
    # Pending flag consumed; "took extra turn" flag now set so Journey
    # can't be re-bought on the granted extra turn.
    assert player.journey_extra_turn_pending is False
    assert player.took_extra_turn_last_turn is True


def test_journey_extra_turn_blocks_a_third_in_a_row():
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    journey = get_event("Journey")
    journey.on_buy(state, player)
    state.handle_cleanup_phase()
    # We are now about to take the Journey-granted extra turn.
    assert player.took_extra_turn_last_turn is True
    # On that extra turn, journey_used_this_turn resets but
    # took_extra_turn_last_turn keeps Journey unbuyable (no 3rd in a row).
    state.handle_start_phase()
    assert player.journey_used_this_turn is False
    assert not journey.may_be_bought(state, player)


def test_journey_kept_actions_discard_at_end_of_extra_turn():
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    village = get_card("Village")
    player.in_play = [village]
    journey = get_event("Journey")
    journey.on_buy(state, player)
    state.handle_cleanup_phase()
    assert village in player.in_play
    # Cycle through start of the extra turn, then its cleanup.
    state.handle_start_phase()
    state.handle_cleanup_phase()
    assert village not in player.in_play
    # After the second cleanup, draw-5 may have shuffled the discard back
    # into the deck; the village must end up in the player's possession
    # (hand/deck/discard), but never in the trash.
    assert village in player.hand + player.deck + player.discard
    assert village not in state.trash
    # took_extra_turn_last_turn cleared so Journey is buyable again next turn.
    assert player.took_extra_turn_last_turn is False


def test_journey_lockout_clears_at_turn_start():
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    journey = get_event("Journey")
    journey.on_buy(state, player)
    assert player.journey_used_this_turn is True
    # Cycle: end turn (player 0) → next player → back to player 0.
    state.handle_cleanup_phase()  # Player 0's cleanup, schedules extra turn.
    # Before player 0's extra turn starts, the extra-turn flag is still set;
    # simulate the extra turn itself completing without buying Journey.
    state.handle_start_phase()
    state.handle_cleanup_phase()
    # Now opponent's turn, then back to player 0.
    state.current_player_index = 1
    state.handle_start_phase()
    state.handle_cleanup_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    assert player.journey_used_this_turn is False
    assert journey.may_be_bought(state, player)


def test_journey_blocked_after_outpost_extra_turn():
    """Journey can't be bought during an Outpost-granted extra turn (would be
    a 3rd turn in a row)."""
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    # Simulate cleanup of the Outpost-buy turn having scheduled an extra turn.
    player.outpost_taken_last_turn = True
    player.took_extra_turn_last_turn = True
    journey = get_event("Journey")
    assert not journey.may_be_bought(state, player)


def test_journey_blocked_during_seize_the_day_extra_turn():
    """Regression: Journey must also be unbuyable during a Seize the Day
    extra turn — that would also be a 3rd turn in a row."""
    state = _make_state(num_players=2)
    player = state.players[0]
    state.current_player_index = 0
    seize = get_event("Seize the Day")
    seize.on_buy(state, player)
    # End the Seize-the-Day-buy turn; cleanup should record that the next
    # turn is an extra turn from any source.
    state.handle_cleanup_phase()
    assert player.took_extra_turn_last_turn is True
    state.handle_start_phase()
    journey = get_event("Journey")
    assert not journey.may_be_bought(state, player)
