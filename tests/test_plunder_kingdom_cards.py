"""Tests for the 31 newly added Plunder kingdom cards."""



from dominion.cards.registry import get_card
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

    def should_play_falconer(self, *args, **kwargs):
        return True

    def choose_quartermaster_option(self, state, player, mat, candidates):
        if len(mat) >= 2:
            return "take", max(mat, key=lambda c: (c.cost.coins, c.name))
        pool = [c for c in candidates if not c.is_victory] or candidates
        if not pool:
            return "take", (mat[0] if mat else None)
        return "gain", max(pool, key=lambda c: (c.cost.coins, c.name))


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


def test_jewelled_egg_gives_a_buy_and_coin_without_loot():
    state = _make_state()
    player = state.current_player
    egg = get_card("Jewelled Egg")
    state.gain_card(player, egg)
    assert player.gained_cards_this_turn == ["Jewelled Egg"]
    player.discard.remove(egg)
    player.in_play.append(egg)
    egg.on_play(state)
    assert player.buys == 2
    assert player.coins == 1
    assert player.gained_cards_this_turn == ["Jewelled Egg"]


def test_jewelled_egg_trash_gains_loot():
    state = _make_state()
    player = state.current_player
    egg = get_card("Jewelled Egg")
    pre_buys = player.buys
    pre_coins = player.coins
    state.trash_card(player, egg)
    from dominion.cards.plunder import LOOT_CARD_NAMES

    assert player.gained_cards_this_turn[0] in LOOT_CARD_NAMES
    assert player.buys == pre_buys
    assert player.coins == pre_coins


def test_search_gains_loot_on_duration():
    state = _make_state()
    player = state.current_player
    search = get_card("Search")
    player.duration.append(search)
    pre_count = len(player.discard)
    search.on_duration(state)
    assert len(player.discard) > pre_count


def test_abundance_gains_loot_next_turn():
    state = _make_state()
    player = state.current_player
    abundance = get_card("Abundance")
    player.duration.append(abundance)
    pre_count = len(player.discard)
    abundance.on_duration(state)
    assert len(player.discard) > pre_count


def test_buried_treasure_gives_coins_next_turn():
    state = _make_state()
    player = state.current_player
    bt = get_card("Buried Treasure")
    player.duration.append(bt)
    pre = player.coins
    bt.on_duration(state)
    assert player.coins == pre + 3


def test_longship_gives_actions_now_and_cards_next_turn():
    state = _make_state()
    player = state.current_player
    longship = get_card("Longship")
    pre_actions = player.actions
    longship.on_play(state)
    assert player.actions == pre_actions + 2
    # Set up deck and trigger duration.
    player.deck = [get_card("Copper") for _ in range(5)]
    pre_hand = len(player.hand)
    longship.on_duration(state)
    assert len(player.hand) == pre_hand + 2


def test_silver_mine_gains_silver_to_hand_immediately():
    state = _make_state()
    player = state.current_player
    sm = get_card("Silver Mine")
    pre_silvers = sum(1 for c in player.hand if c.name == "Silver")
    sm.on_play(state)
    assert sm not in player.duration
    post_silvers = sum(1 for c in player.hand if c.name == "Silver")
    assert post_silvers == pre_silvers + 1


def test_sack_of_loot_gains_loot_on_play():
    state = _make_state()
    player = state.current_player
    sol = get_card("Sack of Loot")
    pre = len(player.discard)
    sol.play_effect(state)
    assert len(player.discard) > pre


def test_kings_cache_plays_treasure_three_times():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Silver")]
    pre_coins = player.coins
    kc = get_card("King's Cache")
    kc.on_play(state)
    assert player.coins - pre_coins == 6


def test_mapmaker_puts_2_into_hand():
    state = _make_state()
    player = state.current_player
    player.deck = [
        get_card("Copper"),
        get_card("Silver"),
        get_card("Gold"),
        get_card("Estate"),
    ]
    pre_hand = len(player.hand)
    mm = get_card("Mapmaker")
    mm.on_play(state)
    # 2 cards into hand.
    assert len(player.hand) == pre_hand + 2


def test_swamp_shacks_draws_one_per_three_cards_in_play():
    state = _make_state()
    me = state.current_player
    me.deck = [get_card("Copper") for _ in range(10)]
    me.hand = []
    pre_actions = me.actions
    # Two cards already in play (a Duration from last turn and a Copper),
    # plus Swamp Shacks itself = 3 cards in play -> +1 Card.
    me.in_play = [get_card("Quartermaster"), get_card("Copper")]
    sh = get_card("Swamp Shacks")
    me.in_play.append(sh)
    sh.on_play(state)
    assert me.actions == pre_actions + 2
    assert len(me.hand) == 1
    # Six cards in play -> +2 Cards; five -> still +1 (round down).
    me.hand = []
    me.in_play = [get_card("Copper") for _ in range(5)] + [sh]
    sh.on_play(state)
    assert len(me.hand) == 2
    me.hand = []
    me.in_play = [get_card("Copper") for _ in range(4)] + [sh]
    sh.on_play(state)
    assert len(me.hand) == 1


def test_swamp_shacks_is_not_an_attack():
    sh = get_card("Swamp Shacks")
    assert not sh.is_attack
    assert sh.stats.coins == 0 and sh.stats.cards == 0


def test_fisherman_basic_play():
    state = _make_state()
    player = state.current_player
    pre_coins = player.coins
    pre_actions = player.actions
    fish = get_card("Fisherman")
    fish.on_play(state)
    # +1 Card draws, +1 Action, +$1.
    assert player.coins == pre_coins + 1
    assert player.actions == pre_actions + 1


def test_fisherman_cost_with_empty_discard():
    state = _make_state()
    player = state.current_player
    player.discard = []
    fish = get_card("Fisherman")
    # Empty discard → costs $2 (the $3 discount from card text).
    assert state.get_card_cost(player, fish) == 2


def test_fisherman_full_cost_with_non_empty_discard():
    state = _make_state()
    player = state.current_player
    player.discard = [get_card("Copper")]
    fish = get_card("Fisherman")
    assert state.get_card_cost(player, fish) == 5


def test_fisherman_cost_uses_active_player_discard():
    """Fisherman's discount keys off the active player's discard. During
    that turn, every cost query (including off-turn queries for other
    players' gains, e.g. Changeling exchanges) sees the same cost the
    active player sees."""
    state = _make_state(num_players=2)
    me = state.players[0]
    foe = state.players[1]
    state.current_player_index = 0
    fish = get_card("Fisherman")

    # Active player has empty discard → $2 globally.
    me.discard = []
    foe.discard = [get_card("Copper")]
    assert state.get_card_cost(me, fish) == 2
    assert state.get_card_cost(foe, fish) == 2

    # Active player has non-empty discard → $5 globally, even if foe's
    # discard is empty.
    me.discard = [get_card("Copper")]
    foe.discard = []
    assert state.get_card_cost(me, fish) == 5
    assert state.get_card_cost(foe, fish) == 5


def test_maroon_draws_per_type():
    state = _make_state()
    player = state.current_player
    # Witch has 2 types: Action and Attack.
    player.hand = [get_card("Witch")]
    player.deck = [get_card("Copper") for _ in range(5)]
    pre_hand = len(player.hand)
    maroon = get_card("Maroon")
    # Override AI to always pick the Witch.
    class PickWitch:
        name = "x"
        def choose_action(self, *a, **k): return None
        def choose_card_to_trash(self, state, choices):
            for c in choices:
                if c is not None and c.name == "Witch":
                    return c
            return None
    player.ai = PickWitch()
    maroon.on_play(state)
    # Witch trashed (-1) + 4 cards drawn (Action, Attack types).
    assert len(player.hand) == pre_hand - 1 + 4


def test_pendant_adds_one_per_distinct_treasure_in_play():
    state = _make_state()
    player = state.current_player
    player.in_play = [
        get_card("Pendant"),
        get_card("Copper"),
        get_card("Silver"),
        get_card("Gold"),
    ]
    pre_coins = player.coins
    player.in_play[0].on_play(state)
    assert player.coins - pre_coins == 4


def test_quartermaster_gains_card_to_mat_first_turn():
    state = _make_state()
    player = state.current_player
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    state._handle_quartermaster_start_of_turn(player)
    # Mat now contains a card up to $4.
    assert len(qm.set_aside) == 1


def test_quartermaster_takes_one_card_per_turn():
    state = _make_state()
    player = state.current_player
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    qm.set_aside = [get_card("Silver"), get_card("Gold")]
    pre_hand = len(player.hand)
    state._handle_quartermaster_start_of_turn(player)
    # "put a card from this into your hand" -- exactly one card leaves the mat.
    assert len(player.hand) == pre_hand + 1
    assert [c.name for c in qm.set_aside] == ["Silver"]
    assert any(c.name == "Gold" for c in player.hand)


def test_quartermaster_mat_cards_count_as_owned():
    state = _make_state()
    player = state.current_player
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    qm.set_aside = [get_card("Estate")]
    assert any(c.name == "Estate" for c in player.all_cards())


def _armed_shrine(state, player):
    ss = get_card("Secluded Shrine")
    player.in_play.append(ss)
    ss.on_play(state)
    assert ss in player.duration
    assert ss.shrine_armed
    return ss


def test_secluded_shrine_gives_only_one_coin():
    state = _make_state()
    player = state.current_player
    pre_coins, pre_buys = player.coins, player.buys
    _armed_shrine(state, player)
    assert player.coins == pre_coins + 1
    assert player.buys == pre_buys


def test_secluded_shrine_trashes_up_to_two_on_next_treasure_gain():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Curse"), get_card("Curse"), get_card("Copper")]
    ss = _armed_shrine(state, player)
    pre_trash = len(state.trash)
    # Gaining a non-Treasure does nothing.
    state.supply["Village"] -= 1
    state.gain_card(player, get_card("Village"))
    assert len(state.trash) == pre_trash
    assert ss.shrine_armed
    # Gaining a Treasure fires it: two Curses trashed, Copper kept.
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert len(state.trash) == pre_trash + 2
    assert [c.name for c in player.hand] == ["Copper"]
    assert not ss.shrine_armed
    # Fired on the owner's own turn: it is no longer a pending Duration, so
    # this turn's Clean-up discards it from play.
    assert ss not in player.duration
    assert ss in player.in_play


def test_secluded_shrine_fires_only_once():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Curse"), get_card("Curse"), get_card("Curse")]
    _armed_shrine(state, player)
    pre_trash = len(state.trash)
    state.supply["Silver"] -= 2
    state.gain_card(player, get_card("Silver"))
    state.gain_card(player, get_card("Silver"))
    assert len(state.trash) == pre_trash + 2


def test_secluded_shrine_waits_across_turns():
    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    ss = _armed_shrine(state, player)
    # Owner's next duration phase: nothing gained yet, so it stays in play.
    state.do_duration_phase()
    assert ss in player.duration
    assert ss.duration_persistent


def test_shaman_gains_from_trash():
    """Shaman's gain is a game-wide start-of-turn rule, not a Duration effect."""
    state = _make_state()
    state.supply["Shaman"] = 10
    player = state.current_player
    state.trash.append(get_card("Gold"))
    sh = get_card("Shaman")
    assert not sh.is_duration
    player.in_play.append(sh)
    sh.on_play(state)
    assert sh not in player.duration
    assert player.coins == 1
    # Nothing is gained on play; the gain happens at the start of a turn.
    assert not any(c.name == "Gold" for c in player.discard + player.hand)
    state._handle_shaman_start_of_turn(player)
    assert any(c.name == "Gold" for c in player.discard + player.hand)
    assert not any(c.name == "Gold" for c in state.trash)


def test_cutthroat_attacks_to_three():
    state = _make_state(num_players=2)
    me = state.players[0]
    foe = state.players[1]
    state.current_player_index = 0
    foe.hand = [get_card("Copper") for _ in range(5)]
    cut = get_card("Cutthroat")
    me.in_play.append(cut)
    cut.on_play(state)
    assert len(foe.hand) == 3


def test_frigate_attacks_to_four_next_turn():
    state = _make_state(num_players=2)
    me = state.players[0]
    foe = state.players[1]
    state.current_player_index = 0
    foe.hand = [get_card("Copper") for _ in range(5)]
    fr = get_card("Frigate")
    me.duration.append(fr)
    fr.on_duration(state)
    assert len(foe.hand) == 4


def test_landing_party_top_decks_treasure():
    state = _make_state()
    player = state.current_player
    lp = get_card("Landing Party")
    state.landing_party_pending.setdefault(id(player), []).append(lp)
    player.duration.append(lp)
    # Now gain a Silver - landing party should top-deck both.
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    # Top of deck (last position) should be the Silver, with LP just below.
    assert len(player.deck) >= 2
    top_two = [c.name for c in player.deck[-2:]]
    assert "Silver" in top_two
    assert "Landing Party" in top_two


def test_mining_road_plays_gained_treasure_without_gaining_another():
    state = _make_state()
    player = state.current_player
    mr = get_card("Mining Road")
    player.in_play.append(mr)
    mr.on_play(state)
    silver = get_card("Silver")
    gold_before = state.supply["Gold"]
    state.supply["Silver"] -= 1
    state.gain_card(player, silver)
    assert silver in player.in_play
    assert player.coins == 4  # Road's $2 and the gained Silver's $2.
    assert state.supply["Gold"] == gold_before
    assert player.mining_road_uses == 0


def test_crucible_pays_only_for_the_card_it_trashes():
    state = _make_state()
    player = state.current_player
    state.current_player_index = 0
    state.trash_card(player, get_card("Curse"))
    state.trash_card(player, get_card("Curse"))
    assert player.cards_trashed_this_turn == 2
    cr = get_card("Crucible")
    player.in_play.append(cr)
    pre = player.coins
    player.hand = []
    cr.play_effect(state)
    assert player.coins == pre
    player.hand = [get_card("Gold")]
    cr.play_effect(state)
    assert player.coins == pre + 6


def test_cabin_boy_gives_coins_next_turn():
    state = _make_state()
    state.supply = {"Copper": 10, "Silver": 10, "Gold": 10}
    player = state.current_player
    cb = get_card("Cabin Boy")
    player.duration.append(cb)
    pre = player.coins
    cb.on_duration(state)
    # No Duration cards available → +$2 path.
    assert player.coins == pre + 2


def test_gondola_pays_two_next_turn():
    state = _make_state()
    player = state.current_player
    g = get_card("Gondola")
    player.duration.append(g)
    pre = player.coins
    g.on_duration(state)
    assert player.coins == pre + 2


def test_rope_draws_before_optional_trash_next_turn():
    state = _make_state()
    player = state.current_player
    rope = get_card("Rope")
    estate = get_card("Estate")
    player.hand = []
    player.deck = [estate]
    rope.on_play(state)
    assert player.buys == 2
    assert player.coins == 1
    state.do_duration_phase()
    assert player.coins == 1
    assert estate in state.trash


def test_grotto_sets_aside_then_redraws():
    state = _make_state()
    player = state.current_player
    # Default policy sets aside dead cards only; Coppers stay as money.
    player.hand = [get_card("Estate") for _ in range(4)] + [get_card("Copper")]
    player.deck = [get_card("Silver") for _ in range(4)]
    grotto = get_card("Grotto")
    player.in_play.append(grotto)
    grotto.on_play(state)
    assert len(grotto.set_aside) == 4
    assert [c.name for c in player.hand] == ["Copper"]
    assert grotto in player.duration
    grotto.on_duration(state)
    # Set-aside cards were discarded and 4 fresh cards drawn.
    assert sum(1 for c in player.discard if c.name == "Estate") == 4
    assert len(player.hand) == 5
    assert not grotto.duration_persistent


def test_grotto_with_nothing_to_set_aside_does_not_stay_in_play():
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Copper"), get_card("Silver")]
    grotto = get_card("Grotto")
    player.in_play.append(grotto)
    grotto.on_play(state)
    assert grotto.set_aside == []
    assert grotto not in player.duration
    assert player.actions >= 1


def test_tools_gains_an_opponents_card_from_supply():
    state = _make_state(2)
    player, other = state.players
    village = get_card("Village")
    other.in_play = [village]
    get_card("Tools").on_play(state)
    assert player.gained_cards_this_turn == ["Village"]
    assert state.supply["Village"] == 9
    assert other.in_play == [village]
    assert player.discard[-1] is not village


def test_siren_curses_others_and_draws_to_eight_next_turn():
    state = _make_state(num_players=2)
    me = state.players[0]
    foe = state.players[1]
    state.current_player_index = 0
    pre_curses = sum(1 for c in foe.discard if c.name == "Curse")
    siren = get_card("Siren")
    me.in_play.append(siren)
    siren.on_play(state)
    # Foe should have a Curse.
    assert sum(1 for c in foe.discard if c.name == "Curse") == pre_curses + 1
    me.hand = [get_card("Estate") for _ in range(5)]
    me.deck = [get_card("Gold") for _ in range(5)]
    state.do_duration_phase()
    assert len(me.hand) == 8


def test_fortune_hunter_plays_treasure_from_top_of_deck():
    state = _make_state()
    player = state.current_player
    player.deck = [get_card("Estate"), get_card("Silver"), get_card("Estate")]
    fh = get_card("Fortune Hunter")
    pre_coins = player.coins
    fh.on_play(state)
    # Silver played → +$2; plus Fortune Hunter's stat +$2 = +$4.
    assert player.coins == pre_coins + 4


def test_landing_party_top_decks_treasure_gained_to_hand():
    """Regression for PR #193 review: Landing Party should resolve even when
    the gained Treasure was placed somewhere other than discard/deck (e.g.
    Mine's gain-to-hand)."""
    state = _make_state()
    player = state.current_player
    lp = get_card("Landing Party")
    state.landing_party_pending.setdefault(id(player), []).append(lp)
    player.duration.append(lp)
    # Simulate a treasure that's already been placed in hand by some prior
    # gain-to-hand effect; the on-gain handler still needs to find and
    # top-deck it.
    silver = get_card("Silver")
    player.hand.append(silver)
    # Invoke the gain hook directly with the in-hand card.
    state._handle_landing_party_gain(player, silver)
    # Silver should now be on top of the deck along with Landing Party.
    assert silver not in player.hand
    top_two = [c.name for c in player.deck[-2:]]
    assert "Silver" in top_two
    assert "Landing Party" in top_two


def test_secluded_shrine_updates_turn_trash_count():
    """Cards trashed by Secluded Shrine's Treasure-gain trigger must count
    toward cards_trashed_this_turn for Goatherd."""
    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    state.handle_start_phase()
    player.hand = [get_card("Curse"), get_card("Curse")]
    _armed_shrine(state, player)
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert player.cards_trashed_this_turn == 2


def test_quartermaster_routes_gain_through_gain_card_hooks():
    """Regression for PR #193 review: Quartermaster's start-of-turn gain
    must run through gain_card so on-gain bookkeeping (e.g.
    cards_gained_this_turn, gained_cards_this_turn) fires."""
    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    qm = get_card("Quartermaster")
    qm.duration_persistent = True
    player.duration.append(qm)
    # Cycle to player 0's next turn so the start-of-turn handler fires.
    state.current_player_index = 1
    state.handle_start_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    # Quartermaster mat should have one card.
    mat = qm.set_aside
    assert len(mat) == 1
    gained_name = mat[0].name
    # gain_card-side bookkeeping must have run.
    assert gained_name in player.gained_cards_this_turn
    assert player.cards_gained_this_turn >= 1


def test_quartermaster_respects_watchtower_topdeck():
    """Regression for PR #206 review (P2): when a Quartermaster gain
    triggers a Watchtower topdeck reaction, the gained card must end up
    on top of the player's deck — NOT on the Quartermaster mat. The
    player's choice of destination via on-gain reactions takes
    precedence over Quartermaster's "onto this" placement."""

    class _TopdeckAI(_NullAI):
        def choose_watchtower_reaction(self, state, player, card):
            return "topdeck"

    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    player.ai = _TopdeckAI()
    # Watchtower must be in the player's hand to react.
    player.hand.append(get_card("Watchtower"))
    qm = get_card("Quartermaster")
    qm.duration_persistent = True
    player.duration.append(qm)

    state._handle_quartermaster_start_of_turn(player)

    # QM mat should be empty: Watchtower's topdeck reaction wins.
    mat = qm.set_aside
    assert mat == [], (
        "Watchtower topdeck reaction should redirect the gain off the "
        f"Quartermaster mat; mat was {[c.name for c in mat]}"
    )
    # The gained card must be on top of the deck (last element).
    assert player.deck, "Topdecked card should be in the deck"
    top = player.deck[-1]
    assert top.cost.coins <= 4
    assert top.is_treasure or top.is_action or top.is_victory


def test_quartermaster_no_watchtower_keeps_card_on_mat():
    """Regression for PR #206 review (P2): when no on-gain reaction
    redirects the gain, Quartermaster's normal behavior must still apply
    — the gained card lands on the Quartermaster mat, not in the
    discard."""
    state = _make_state(num_players=1)
    state.current_player_index = 0
    player = state.players[0]
    qm = get_card("Quartermaster")
    qm.duration_persistent = True
    player.duration.append(qm)
    pre_discard = len(player.discard)

    state._handle_quartermaster_start_of_turn(player)

    mat = qm.set_aside
    assert len(mat) == 1, (
        "Without a Watchtower redirect the gain must land on the QM mat"
    )
    # Card was not left in discard.
    assert len(player.discard) == pre_discard


def test_river_shrine_cleanup_gain_eligible_for_deliver():
    """Regression for PR #206 review (P1): cleanup-start hooks (River
    Shrine, Improve) gain cards that are still part of THIS turn. If the
    player bought Deliver and had not gained yet, those cleanup-start
    gains MUST be eligible for Deliver's "set aside the next gain this
    turn" trigger — i.e. the deliver_pending_count reset must happen
    AFTER cleanup-start hooks run, not before."""
    from dominion.events.registry import get_event

    class _PickSilverAI(_NullAI):
        def choose_buy(self, state, choices):
            for c in choices:
                if c is not None and getattr(c, "name", "") == "Silver":
                    return c
            for c in choices:
                if c is not None:
                    return c
            return None

    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    player.ai = _PickSilverAI()
    # Buy Deliver to queue a pending set-aside.
    deliver = get_event("Deliver")
    deliver.on_buy(state, player)
    assert player.deliver_pending_count == 1
    # Set up River Shrine in play with no buy-phase gains so its
    # cleanup-start hook will fire and gain a card.
    river = get_card("River Shrine")
    player.in_play.append(river)
    player.cards_gained_this_buy_phase = 0
    state.supply["River Shrine"] = 10
    # Run cleanup. River Shrine should gain a card during cleanup; that
    # gain should be intercepted by Deliver and set aside.
    pre_set_aside = list(player.deliver_set_aside)
    state.handle_cleanup_phase()
    # River Shrine's cleanup-start gain was set aside by Deliver.
    assert len(player.deliver_set_aside) == len(pre_set_aside) + 1, (
        "River Shrine's cleanup-start gain should be set aside by "
        "Deliver — the deliver reset must run AFTER cleanup-start hooks"
    )
    # Pending count cleared after cleanup (turn boundary).
    assert player.deliver_pending_count == 0
    # Cycle to next turn for player 0; set-aside card returns to hand.
    state.current_player_index = 1
    state.handle_start_phase()
    state.current_player_index = 0
    state.handle_start_phase()
    # The set-aside card should now be in hand.
    assert player.deliver_set_aside == []


def test_quartermaster_gained_trail_plays_itself_and_skips_the_mat():
    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.current_player
    player.deck = [get_card("Copper") for _ in range(5)]
    player.hand = []
    state.supply["Trail"] = 10
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    player.in_play.append(qm)

    class _TrailAI(_NullAI):
        def choose_quartermaster_option(self, state, player, mat, candidates):
            return "gain", next(c for c in candidates if c.name == "Trail")

    player.ai = _TrailAI()
    state._handle_quartermaster_start_of_turn(player)
    assert qm.set_aside == []
    assert any(c.name == "Trail" for c in player.in_play)
    assert len(player.hand) == 1


def test_quartermaster_copies_keep_separate_piles():
    """Cards are set aside on a specific Quartermaster and only that copy may
    take them: a second copy cannot take the Silver the first just gained."""
    state = _make_state()
    player = state.current_player
    first, second = get_card("Quartermaster"), get_card("Quartermaster")
    player.duration.extend([first, second])
    player.hand = []

    class _BankThenTakeAI(_NullAI):
        def choose_quartermaster_option(self, state, player, mat, candidates):
            silver = next((c for c in mat if c.name == "Silver"), None)
            if silver is not None:
                return "take", silver
            return "gain", next(c for c in candidates if c.name == "Silver")

    player.ai = _BankThenTakeAI()
    state._handle_quartermaster_start_of_turn(player)
    assert [c.name for c in first.set_aside] == ["Silver"]
    assert [c.name for c in second.set_aside] == ["Silver"]
    assert player.hand == []


def test_quartermaster_pile_survives_game_state_clone():
    """The endgame guard scores a deep-copied state; set-aside cards must
    still count as the cloned player's."""
    import copy

    state = _make_state()
    player = state.current_player
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    qm.set_aside = [get_card("Copper"), get_card("Estate")]
    clone = copy.deepcopy(state)
    clone_player = clone.players[0]
    assert clone_player is not player
    assert clone_player.count_in_deck("Copper") == player.count_in_deck("Copper")
    assert any(c.name == "Estate" for c in clone_player.all_cards())
    assert clone_player.get_victory_points(clone) == player.get_victory_points(state)


def test_quartermaster_rejects_gains_outside_the_offer():
    state = _make_state()
    player = state.current_player
    qm = get_card("Quartermaster")
    player.duration.append(qm)
    gold_before = state.supply["Gold"]

    class _GoldAI(_NullAI):
        def choose_quartermaster_option(self, state, player, mat, candidates):
            return "gain", get_card("Gold")

    player.ai = _GoldAI()
    state._handle_quartermaster_start_of_turn(player)
    # An illegal pick requests the shared legal fallback (never the Gold).
    assert len(qm.set_aside) == 1 and qm.set_aside[0].name != "Gold"
    assert state.supply["Gold"] == gold_before
    qm.set_aside.clear()

    class _BogusModeAI(_NullAI):
        def choose_quartermaster_option(self, state, player, mat, candidates):
            return "steal", candidates[0]

    player.ai = _BogusModeAI()
    supply_before = dict(state.supply)
    state._handle_quartermaster_start_of_turn(player)
    assert qm.set_aside == []
    assert state.supply == supply_before


def test_secluded_shrine_fired_off_turn_is_discarded_exactly_once():
    """A Shrine that fires on another player's turn (e.g. from an opponent's
    Messenger distribution) must not sit in both ``duration`` and
    ``in_play``: the duration phase would discard it and Clean-up would
    discard the same object again, duplicating the card."""
    state = _make_state(num_players=2)
    state.current_player_index = 0
    player = state.players[0]
    player.hand = [get_card("Curse")]
    ss = _armed_shrine(state, player)

    # Opponent's turn: the owner gains a Silver and the Shrine fires.
    state.current_player_index = 1
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert not ss.shrine_armed
    assert ss not in player.duration
    assert ss in player.in_play

    # Owner's next turn: duration phase then Clean-up.
    state.current_player_index = 0
    state.do_duration_phase()
    state.handle_cleanup_phase()

    zones = player.hand + player.deck + player.discard + player.in_play + player.duration
    assert sum(1 for c in zones if c is ss) == 1
    assert ss not in player.in_play
    assert ss not in player.duration


def test_secluded_shrine_replays_stack_their_triggers():
    """Daimyo / Throne Room replays each add a trigger: the next Treasure
    gain then allows up to 2 trashes per play."""
    state = _make_state()
    player = state.current_player
    player.hand = [get_card("Curse") for _ in range(4)]
    ss = get_card("Secluded Shrine")
    player.in_play.append(ss)
    ss.on_play(state)
    ss.on_play(state)
    assert ss.shrine_charges == 2
    pre_trash = len(state.trash)
    state.supply["Silver"] -= 1
    state.gain_card(player, get_card("Silver"))
    assert len(state.trash) == pre_trash + 4
    assert not ss.shrine_armed
