"""Tests for Menagerie kingdom cards."""

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from tests.utils import DummyAI, ChooseFirstActionAI


def _two_player_state(extra_kingdom=None):
    extra_kingdom = extra_kingdom or []
    ai1 = ChooseFirstActionAI()
    ai2 = ChooseFirstActionAI()
    state = GameState(players=[])
    kingdom = [get_card("Village")] + extra_kingdom
    state.initialize_game([ai1, ai2], kingdom)
    state.supply.setdefault("Horse", 30)
    state.supply.setdefault("Curse", 10)
    state.supply.setdefault("Silver", 40)
    state.supply.setdefault("Gold", 30)
    state.supply.setdefault("Estate", 8)
    state.supply.setdefault("Duchy", 8)
    state.supply.setdefault("Province", 8)
    state.supply.setdefault("Copper", 46)
    return state, state.players[0], state.players[1]


def test_supplies_gains_a_horse_on_top_each_play():
    state, p1, _ = _two_player_state([get_card("Supplies")])
    supplies = get_card("Supplies")
    p1.in_play = [supplies]
    for _ in range(2):
        supplies.on_play(state)
    assert state.supply["Horse"] == 28
    assert [c.name for c in p1.deck[-2:]] == ["Horse", "Horse"]
    assert p1.gained_cards_this_turn == ["Horse", "Horse"]


def test_supplies_registers_horse_non_supply_pile():
    state = GameState(players=[])
    state.initialize_game([ChooseFirstActionAI(), ChooseFirstActionAI()], [get_card("Supplies")])

    assert state.supply["Horse"] == 30
    assert "Horse" in state.non_supply_pile_names


def test_gaining_supplies_does_not_gain_horse():
    state = GameState(players=[])
    state.initialize_game([DummyAI(), DummyAI()], [get_card("Supplies")])
    p1 = state.players[0]

    state.supply["Supplies"] -= 1
    state.gain_card(p1, get_card("Supplies"))

    assert state.supply["Horse"] == 30
    assert p1.gained_cards_this_turn == ["Supplies"]


def test_camel_train_exiles_non_victory():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Camel Train")]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Gold" or c.name == "Silver" or c.name == "Copper" for c in p1.exile)
    # The exiled card is not a Victory
    for c in p1.exile:
        assert not c.is_victory


def test_camel_train_exiles_gold_on_gain():
    state, p1, _ = _two_player_state()
    state.supply["Camel Train"] = state.supply.get("Camel Train", 10)
    state.supply["Camel Train"] -= 1
    state.gain_card(p1, get_card("Camel Train"))
    assert any(c.name == "Gold" for c in p1.exile)


def test_goatherd_draws_for_trashes_by_player_to_right_last_turn():
    state, p1, p2 = _two_player_state()
    state.current_player_index = 1
    state.trash_card(p2, get_card("Estate"))
    state.trash_card(p2, get_card("Copper"))
    state.handle_cleanup_phase()
    assert state.current_player is p1
    assert p2.cards_trashed_last_turn == 2
    p1.hand = []
    p1.deck = [get_card("Silver"), get_card("Gold")]
    get_card("Goatherd").on_play(state)
    assert [c.name for c in p1.hand] == ["Gold", "Silver"]
    assert p1.coins == 0


def test_stockpile_exiles_itself_when_played():
    state, p1, _ = _two_player_state()
    s = get_card("Stockpile")
    p1.in_play = [s]
    s.on_play(state)
    assert s in p1.exile
    assert s not in p1.in_play
    assert p1.coins == 3
    assert p1.buys == 2  # base 1 + 1 from card


def test_gaining_stockpile_discards_all_exiled_copies_in_addition():
    """Menagerie Exile rule: gaining a card lets you discard ALL exiled
    copies of it — in addition to the gain, never instead of it."""
    state, p1, _ = _two_player_state()
    p1.exile = [get_card("Stockpile"), get_card("Stockpile")]
    state.supply["Stockpile"] = 8

    state.supply["Stockpile"] -= 1
    gained = state.gain_card(p1, get_card("Stockpile"))

    assert gained.name == "Stockpile"
    assert state.supply["Stockpile"] == 7  # pile stays consumed
    assert p1.exile == []
    assert sum(1 for c in p1.discard if c.name == "Stockpile") == 3


def test_discarding_exiled_village_green_triggers_discard_reaction():
    """Discarding a copy from Exile on gain goes through discard_card, so
    non-cleanup discard reactions fire (Village Green: +1 Card +2 Actions)."""
    state, p1, _ = _two_player_state()
    p1.exile = [get_card("Village Green")]
    p1.hand = []
    p1.deck = [get_card("Copper")]
    p1.actions = 0
    state.supply["Village Green"] = 8

    state.supply["Village Green"] -= 1
    state.gain_card(p1, get_card("Village Green"))

    # Reaction resolved now (default AI): +1 Card +2 Actions.
    assert len(p1.hand) == 1
    assert p1.actions == 2
    assert p1.exile == []
    # The gained copy stays discarded; the exiled copy reacts into play.
    assert sum(1 for c in p1.discard if c.name == "Village Green") == 1
    assert sum(1 for c in p1.in_play if c.name == "Village Green") == 1


def test_village_green_reaction_cannot_redraw_itself_during_sir_michael(monkeypatch):
    state, attacker, target = _two_player_state()
    greens = [get_card("Village Green") for _ in range(4)]
    target.hand = greens.copy()
    target.deck = []
    target.discard = []
    target.in_play = []
    draws = []
    original_draw = state.draw_cards

    def bounded_draw(player, count):
        draws.append(count)
        assert len(draws) <= 4, "Discard reaction is redrawing itself"
        return original_draw(player, count)

    monkeypatch.setattr(state, "draw_cards", bounded_draw)
    get_card("Sir Michael")._do_extra(state)
    assert len(target.hand) == 3
    assert len(target.in_play) == 1
    assert not target.discard
    assert state.current_player is attacker
    assert target.actions_played == 1


def test_village_green_reaction_offers_a_way(monkeypatch):
    from dominion.ways.registry import get_way

    state, _, target = _two_player_state()
    otter = get_way("Way of the Otter")
    state.ways = [otter]
    monkeypatch.setattr(target.ai, "choose_way", lambda *args: otter)
    target.hand = []
    target.deck = [get_card("Gold"), get_card("Silver")]
    green = get_card("Village Green")
    state.discard_card(target, green)
    assert len(target.hand) == 2
    assert green in target.in_play
    assert green not in target.discard


def test_village_green_replays_keep_each_deferred_effect(monkeypatch):
    state, player, _ = _two_player_state()
    decisions = iter([False, False, True])
    monkeypatch.setattr(player.ai, "should_play_village_green_now", lambda *args: next(decisions))
    player.hand = []
    player.deck = [get_card("Copper") for _ in range(3)]
    player.actions = 0
    green = get_card("Village Green")
    player.in_play = [green]
    for _ in range(3):
        state.play_action_indirectly(player, green)
    assert len(player.hand) == 1
    assert player.actions == 2
    assert player.duration == [green, green]
    state.do_duration_phase()
    assert len(player.hand) == 3
    assert player.actions == 6
    assert not player.duration


def test_gaining_copper_leaves_bounty_hunter_fodder_in_exile():
    """The discard-from-Exile is optional; the default AI keeps junk
    (Bounty Hunter / Sanctuary fodder) on the mat."""
    state, p1, _ = _two_player_state()
    p1.exile = [get_card("Copper")]

    state.gain_card(p1, get_card("Copper"))

    assert sum(1 for c in p1.exile if c.name == "Copper") == 1
    assert sum(1 for c in p1.discard if c.name == "Copper") == 1


def test_bounty_hunter_no_coin_when_already_exiled():
    state, p1, _ = _two_player_state()
    p1.exile = [get_card("Estate")]
    p1.hand = [get_card("Bounty Hunter"), get_card("Estate")]
    p1.actions = 1
    state.phase = "action"
    state.handle_action_phase()
    # Estate name already exiled → no +$3
    assert p1.coins == 0


def test_bounty_hunter_gives_three_coins_for_new_exile():
    state, p1, _ = _two_player_state()
    p1.hand = [get_card("Bounty Hunter"), get_card("Copper")]
    p1.actions = 1
    state.phase = "action"
    state.handle_action_phase()
    assert p1.coins == 3


def test_bounty_hunter_prefers_scoring_cards_in_value_order():
    state, player, _ = _two_player_state()
    priority = [
        "Colony",
        "Province",
        "Duchy",
        "Estate",
        "Curse",
        "Copper",
    ]
    player.exile = [get_card(name) for name in priority]

    for index, expected in enumerate(priority):
        choices = [get_card(name) for name in reversed(priority[index:])]
        choice = player.ai.choose_card_to_exile_for_bounty_hunter(
            state, player, choices
        )

        assert choice is not None
        assert choice.name == expected


def test_bounty_hunter_fallback_prefers_a_new_card_name():
    state, player, _ = _two_player_state()
    player.exile = [get_card("Black Cat")]
    choices = [get_card("Black Cat"), get_card("Gold")]

    choice = player.ai.choose_card_to_exile_for_bounty_hunter(
        state, player, choices
    )

    assert choice is not None
    assert choice.name == "Gold"


def test_groom_action_gain_horse():
    state, p1, _ = _two_player_state()
    state.supply["Village"] = state.supply.get("Village", 10)
    p1.hand = [get_card("Groom")]
    p1.actions = 1
    state.phase = "action"
    state.handle_action_phase()
    # Should have gained a Village (action) and a Horse
    gained_names = {c.name for c in p1.discard + p1.deck}
    assert "Horse" in gained_names


def test_cavalry_gains_two_horses_on_play():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Cavalry")]
    state.phase = "action"
    state.handle_action_phase()
    horse_count = sum(1 for c in p1.discard if c.name == "Horse")
    assert horse_count == 2


def test_sheepdog_plays_when_gaining():
    state, p1, _ = _two_player_state()
    p1.hand = [get_card("Sheepdog")]
    # Trigger gain
    state.supply["Silver"] -= 1
    state.gain_card(p1, get_card("Silver"))
    # Sheepdog should be in play (after self-trigger), and we drew 2 cards.
    assert any(c.name == "Sheepdog" for c in p1.in_play)


def test_sleigh_puts_gained_card_into_hand():
    state, p1, _ = _two_player_state()
    p1.hand = [get_card("Sleigh")]
    state.phase = "treasure"  # Silver is useful now; Sleigh cannot be played.
    state.supply["Silver"] -= 1
    state.gain_card(p1, get_card("Silver"))
    # Silver should be in hand (Sleigh used 'hand' option)
    assert any(c.name == "Silver" for c in p1.hand)
    assert any(c.name == "Sleigh" for c in p1.discard)


def test_falconer_play_gains_cheaper_card_to_hand():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Falconer")]
    state.supply["Silver"] = state.supply.get("Silver", 40)
    state.phase = "action"
    state.handle_action_phase()
    # Falconer cost = $5; should have gained a card costing < $5 (Silver) into hand
    assert any(c.name in ("Silver", "Village", "Estate") for c in p1.hand)


def test_kiln_gains_copy_of_next_play():
    state, p1, _ = _two_player_state()
    state.supply["Village"] = 10
    p1.actions = 1
    # Kiln in play, then play a Village; should gain a Village copy.
    kiln = get_card("Kiln")
    p1.in_play.append(kiln)
    kiln.on_play(state)
    # Now simulate playing a Village (cost=3)
    village = get_card("Village")
    p1.hand = [village]
    state.phase = "action"
    state.handle_action_phase()
    village_gained = sum(1 for c in p1.discard if c.name == "Village")
    assert village_gained == 1


def test_livery_grants_horse_on_gain_4plus():
    state, p1, _ = _two_player_state()
    state.supply["Village"] = state.supply.get("Village", 10)
    p1.in_play.append(get_card("Livery"))
    # Gain a $4 card (Smithy substitute → use Wayfarer? No: use a $4 card.
    # Use Bounty Hunter which is $4.
    state.supply["Bounty Hunter"] = state.supply.get("Bounty Hunter", 10)
    state.supply["Bounty Hunter"] -= 1
    state.gain_card(p1, get_card("Bounty Hunter"))
    horse_count = sum(1 for c in p1.discard if c.name == "Horse")
    assert horse_count == 1


def test_livery_uses_reduced_cost_for_gain_threshold():
    state, p1, _ = _two_player_state()
    state.setup_card_cost_reduction = 1
    p1.in_play.append(get_card("Livery"))
    state.supply["Bounty Hunter"] = 9

    state.gain_card(p1, get_card("Bounty Hunter"))

    assert all(card.name != "Horse" for card in p1.discard)


def test_animal_fair_coin_cost_and_buys_for_empty_piles():
    state, p1, _ = _two_player_state()
    af = get_card("Animal Fair")
    p1.in_play = [get_card("Village"), get_card("Smithy")]
    cost = state.get_card_cost(p1, af)
    assert cost == 7
    state.supply["Village"] = 0
    before = p1.buys
    af.on_play(state)
    assert p1.coins == 4
    assert p1.buys == before + 1


def test_wayfarer_cost_matches_last_gain():
    state, p1, _ = _two_player_state()
    p1.gained_cards_this_turn = ["Silver"]  # Silver costs 3
    wf = get_card("Wayfarer")
    cost = state.get_card_cost(p1, wf)
    assert cost == 3


def test_sanctuary_basics():
    state, p1, _ = _two_player_state()
    p1.hand = [get_card("Sanctuary"), get_card("Estate"), get_card("Copper"), get_card("Copper")]
    p1.actions = 1
    state.phase = "action"
    state.handle_action_phase()
    # Should have +1 buy and have exiled an Estate
    assert any(c.name == "Estate" for c in p1.exile)
    assert p1.buys == 2


def test_black_cat_curses_opponents_when_reacted_off_turn():
    state, p1, p2 = _two_player_state()
    # p2 owns the Black Cat in hand; p1 (current player) gains a Victory
    # card → p2's Black Cat triggers, cursing p1.
    p2.hand.append(get_card("Black Cat"))
    state.supply["Estate"] = state.supply.get("Estate", 8)
    state.supply["Estate"] -= 1
    curses_before = state.supply.get("Curse", 0)
    state.gain_card(p1, get_card("Estate"))
    # The Black Cat owner curses each other player (p1 gets a Curse).
    assert any(c.name == "Curse" for c in p1.exile + p1.discard + p1.deck + p1.hand)
    assert state.supply["Curse"] == curses_before - 1


def test_black_cat_reaction_respects_warlord_hand_limit():
    state, p1, p2 = _two_player_state()
    black_cat = get_card("Black Cat")
    p2.warlord_restriction_count = 1
    p2.in_play = [get_card("Black Cat"), get_card("Black Cat")]
    p2.hand = [black_cat]
    p2.deck = [get_card("Copper"), get_card("Estate")]
    state.supply["Estate"] -= 1
    curses_before = state.supply["Curse"]

    state.gain_card(p1, get_card("Estate"))

    assert black_cat in p2.hand
    assert black_cat not in p2.in_play
    assert state.supply["Curse"] == curses_before
    assert len(p2.hand) == 1


def test_falconer_reacts_to_opponent_gaining_two_type_card():
    state, p1, p2 = _two_player_state()
    falconer = get_card("Falconer")
    p2.hand = [falconer]
    state.supply["Falconer"] = 10
    # p1 gains a Falconer (Action-Reaction: 2 types) -> p2 may play theirs.
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))
    assert falconer in p2.in_play
    assert falconer not in p2.hand
    # The played Falconer gained a card costing < $5 into p2's hand.
    assert len(p2.hand) == 1 and p2.hand[0].cost.coins < 5


def test_falconer_ignores_single_type_gains():
    state, p1, p2 = _two_player_state()
    falconer = get_card("Falconer")
    p2.hand = [falconer]
    state.supply["Gold"] -= 1
    state.gain_card(p1, get_card("Gold"))
    assert falconer in p2.hand
    assert p2.hand == [falconer]


def test_falconer_reacts_to_own_gain():
    state, p1, _ = _two_player_state()
    falconer = get_card("Falconer")
    p1.hand = [falconer]
    state.supply["Falconer"] = 10
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))
    assert falconer in p1.in_play


def test_falconer_never_gains_debt_cost_cards():
    state, p1, _ = _two_player_state()
    state.supply["Daimyo"] = 10
    for name in list(state.supply):
        if name not in {"Daimyo", "Falconer", "Curse"}:
            state.supply[name] = 0
    state.supply["Curse"] = 10
    p1.actions = 1
    p1.hand = [get_card("Falconer")]
    state.phase = "action"
    state.handle_action_phase()
    assert not any(c.name == "Daimyo" for c in p1.hand + p1.discard)


def test_coven_exiles_curse_for_opponent():
    state, p1, p2 = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Coven")]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Curse" for c in p2.exile)


def test_cavalry_on_gain_in_buy_phase_does_not_grant_action():
    """Buying Cavalry returns to action phase but must not grant a free Action."""
    state, p1, _ = _two_player_state()
    state.supply["Cavalry"] = state.supply.get("Cavalry", 10)
    state.phase = "buy"
    p1.actions = 0
    state.supply["Cavalry"] -= 1
    state.gain_card(p1, get_card("Cavalry"))
    # Phase reverts but actions stay at 0 — the card text never grants +1 Action.
    assert state.phase == "action"
    assert p1.actions == 0


def test_multiple_sheepdogs_all_react_to_single_gain():
    """Each Sheepdog in hand should independently react to a gain."""
    state, p1, _ = _two_player_state()
    p1.hand = [get_card("Sheepdog"), get_card("Sheepdog")]
    p1.deck = [get_card("Copper")] * 10
    state.supply["Silver"] -= 1
    state.gain_card(p1, get_card("Silver"))
    # Both Sheepdogs played from hand into in_play.
    assert sum(1 for c in p1.in_play if c.name == "Sheepdog") == 2


def test_sheepdog_reaction_respects_warlord_hand_limit():
    state, p1, _ = _two_player_state()
    sheepdog = get_card("Sheepdog")
    p1.warlord_restriction_count = 1
    p1.in_play = [get_card("Sheepdog"), get_card("Sheepdog")]
    p1.hand = [sheepdog]
    p1.deck = [get_card("Copper"), get_card("Estate")]
    state.supply["Silver"] -= 1

    state.gain_card(p1, get_card("Silver"))

    assert sheepdog in p1.hand
    assert sheepdog not in p1.in_play
    assert len(p1.hand) == 1


def test_sheepdog_off_turn_reacts_for_owner():
    """Sheepdog should draw cards for its owner, not the active player, when
    the gain happens on another player's turn."""
    state, p1, p2 = _two_player_state()
    # p1 is the current player; p2 owns Sheepdog and is gaining a Curse via
    # an opponent's effect (e.g. Black Cat). Simulate by directly gaining on
    # p2 while p1 is the current player.
    p2.hand = [get_card("Sheepdog")]
    p2.deck = [get_card("Estate"), get_card("Estate")]
    p1_hand_before = len(p1.hand)
    state.supply["Curse"] -= 1
    state.gain_card(p2, get_card("Curse"))
    # p2 should have +2 cards drawn (their hand grew by 2 from deck).
    assert any(c.name == "Estate" for c in p2.hand)
    # p1's hand size is unchanged — Sheepdog did not draw for the active player.
    assert len(p1.hand) == p1_hand_before


def test_displace_exiles_and_gains_upgraded_card():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Estate")]
    state.supply["Duchy"] = state.supply.get("Duchy", 8)
    pre_exile = list(p1.exile)
    state.phase = "action"
    state.handle_action_phase()
    # Estate (cost 2) exiled; nothing else moved through exile mat.
    assert any(c.name == "Estate" for c in p1.exile)
    assert len(p1.exile) == len(pre_exile) + 1
    # A non-Estate replacement card costing up to $4 was gained.
    new_cards = p1.discard + p1.deck
    assert any(
        c.name != "Estate" and c.cost.coins <= 4 for c in new_cards
    )


def test_displace_does_not_gain_same_named_card():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Copper")]
    # Restrict supply to only Copper (cost 0) → no differently named affordable
    # card exists, so nothing should be gained.
    state.supply = {"Copper": 40}
    pre_supply = state.supply["Copper"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Copper" for c in p1.exile)
    # Supply Copper count unchanged — no Copper was gained as replacement.
    assert state.supply["Copper"] == pre_supply


def test_displace_can_gain_duration_card():
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Silver (cost $3) → ceiling $5. Wharf is $5 Duration, gainable.
    p1.hand = [get_card("Displace"), get_card("Silver")]
    state.supply = {"Wharf": 10}
    pre_supply = state.supply["Wharf"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    assert state.supply["Wharf"] == pre_supply - 1


def test_displace_rejects_higher_debt_candidates():
    """Exiling an Estate (0 debt) must not allow gaining a card with debt
    cost (e.g. City Quarter at $0 + 8 debt), even if its coin cost fits."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Estate")]
    state.supply = {"City Quarter": 10}
    pre_supply = state.supply["City Quarter"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Estate" for c in p1.exile)
    assert state.supply["City Quarter"] == pre_supply


def test_displace_resolves_knights_top_card_not_pile_placeholder():
    """An ordered pile like Knights should expose its top card as the
    candidate, not the pile placeholder; gaining decrements the pile and
    pops its order list."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Silver ($3) → ceiling $5. Knights are $5; the visible top knight
    # should be a legal Displace target.
    p1.hand = [get_card("Displace"), get_card("Silver")]
    state.supply = {"Knights": 10}
    state.pile_order = dict(getattr(state, "pile_order", {}))
    # Mimic how Knights piles are normally seeded — top of pile is the last
    # element of pile_order["Knights"].
    state.pile_order["Knights"] = ["Dame Anna", "Dame Josephine"]
    pre_supply = state.supply["Knights"]
    pre_order_len = len(state.pile_order["Knights"])
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    assert state.supply["Knights"] == pre_supply - 1
    assert len(state.pile_order["Knights"]) == pre_order_len - 1
    # The placeholder pile name "Knights" must NOT appear in the player's
    # cards (it isn't a real, instantiable card).
    assert not any(
        c.name == "Knights" for c in p1.discard + p1.deck + p1.hand
    )


def test_displace_restores_ordered_pile_when_trader_replaces_gain():
    """If Trader replaces a Displace gain from an ordered pile, the pile's
    supply count and order list must be restored — gain_card's standard
    Trader restore keys off the specific knight name and silently misses
    for the pile placeholder."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [
        get_card("Displace"),
        get_card("Silver"),
        get_card("Trader"),
    ]
    # Force the Trader reaction to fire on any gain.
    p1.ai.should_reveal_trader = lambda *args, **kwargs: True
    state.supply = {"Knights": 10, "Silver": 40}
    state.pile_order = dict(getattr(state, "pile_order", {}))
    state.pile_order["Knights"] = ["Dame Anna", "Dame Josephine"]
    pre_supply = state.supply["Knights"]
    pre_order = list(state.pile_order["Knights"])
    state.phase = "action"
    state.handle_action_phase()
    # Trader should have intercepted the Knight gain and given a Silver
    # instead. The Knights pile must look untouched.
    assert state.supply["Knights"] == pre_supply
    assert state.pile_order["Knights"] == pre_order
    assert any(c.name == "Silver" for c in p1.discard + p1.deck)


def test_displace_does_not_gain_horse_from_non_supply_pile():
    """Horse lives in game_state.supply for lookup convenience but is a
    non-Supply pile per Menagerie rules. Displace must not gain Horses."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Copper ($0) → ceiling $2; Horse ($0) would otherwise fit.
    p1.hand = [get_card("Displace"), get_card("Copper")]
    state.supply = {"Horse": 30}
    pre_supply = state.supply["Horse"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Copper" for c in p1.exile)
    assert state.supply["Horse"] == pre_supply
    assert not any(c.name == "Horse" for c in p1.discard + p1.deck + p1.hand)


def test_displace_skips_non_supply_piles_even_when_untagged():
    """Madman, Mercenary, Imp, etc. are added to state.supply by setup
    paths that don't tag non_supply_pile_names. Their may_be_gained
    must filter them out so Displace can't illegally gain them."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Copper")]
    state.supply = {"Madman": 10, "Mercenary": 10, "Imp": 13}
    pre = dict(state.supply)
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Copper" for c in p1.exile)
    # No non-Supply cards were gained.
    for name, count in pre.items():
        assert state.supply[name] == count


def test_displace_can_gain_grand_market_with_copper_in_play():
    """Grand Market's may_be_bought returns False while Copper is in
    play, but that's a buy-only restriction — Displace gains can still
    target Grand Market."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Copper in play makes Grand Market unbuyable; doesn't block gains.
    p1.in_play.append(get_card("Copper"))
    # Estate ($2) → ceiling $4. Use Silver ($3) → ceiling $5. Grand
    # Market is $6 — too expensive. Use Gold ($6) → ceiling $8.
    p1.hand = [get_card("Displace"), get_card("Gold")]
    state.supply = {"Grand Market": 10}
    pre_supply = state.supply["Grand Market"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Gold" for c in p1.exile)
    assert state.supply["Grand Market"] == pre_supply - 1


def test_displace_skips_split_pile_bottom_when_covered():
    """Catapult/Rocks split pile: while Catapult (top) is present, Rocks
    (bottom) is not gainable via Displace even though Rocks is in supply
    at a permitted cost."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Silver ($3) → ceiling $5. Rocks costs $4; Catapult costs $3.
    p1.hand = [get_card("Displace"), get_card("Silver")]
    state.supply = {"Catapult": 5, "Rocks": 5}
    pre_rocks = state.supply["Rocks"]
    pre_cat = state.supply["Catapult"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    # Rocks is still untouched; only Catapult could legally be gained.
    assert state.supply["Rocks"] == pre_rocks
    assert state.supply["Catapult"] == pre_cat - 1


def test_displace_gain_with_exiled_top_knight_consumes_pile():
    """A copy on the Exile mat no longer replaces the gain (Menagerie rule:
    the gain happens, then exiled copies are discarded in addition), so
    Displace gaining the top Knight consumes the pile normally and the
    previously-exiled copy lands in the discard alongside the gain."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Silver")]
    state.supply = {"Knights": 10}
    state.pile_order = dict(getattr(state, "pile_order", {}))
    state.pile_order["Knights"] = ["Dame Anna", "Dame Josephine"]
    p1.exile.append(get_card("Dame Josephine"))
    pre_supply = state.supply["Knights"]
    pre_order = list(state.pile_order["Knights"])
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    assert state.supply["Knights"] == pre_supply - 1
    assert state.pile_order["Knights"] == pre_order[:-1]
    # Gained copy + the copy discarded from Exile.
    assert sum(1 for c in p1.discard if c.name == "Dame Josephine") == 2
    assert not any(c.name == "Dame Josephine" for c in p1.exile)


def test_displace_does_not_double_restore_pile_on_changeling_exchange():
    """When Displace gains from an ordered pile and Changeling exchanges
    the gain, gain_card's Changeling path already restores the pile.
    Displace must not restore a second time."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    p1.hand = [get_card("Displace"), get_card("Silver")]
    p1.ai.should_exchange_changeling = lambda *args, **kwargs: True
    state.supply = {"Knights": 10, "Changeling": 10}
    state.pile_order = dict(getattr(state, "pile_order", {}))
    state.pile_order["Knights"] = ["Dame Anna", "Dame Josephine"]
    pre_supply = state.supply["Knights"]
    pre_order = list(state.pile_order["Knights"])
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    # After Changeling exchange, the Knights pile must be exactly as it
    # was before — not double-restored. The placeholder count must not
    # exceed pre-game state, and pile_order must not contain duplicates.
    assert state.supply["Knights"] == pre_supply
    assert state.pile_order["Knights"] == pre_order
    assert any(c.name == "Changeling" for c in p1.discard + p1.deck)


def test_displace_uses_effective_cost_for_candidates():
    """Cost-reducing cards in play (e.g. Bridge) must lower a candidate's
    effective cost, allowing a Province-cost gain when discounted."""
    state, p1, _ = _two_player_state()
    p1.actions = 1
    # Bridge in play reduces every card's cost by $1.
    p1.in_play.append(get_card("Bridge"))
    p1.hand = [get_card("Displace"), get_card("Silver")]  # Silver costs $3
    # Supply contains Gold ($6, but $5 with Bridge). Silver's effective cost
    # is $2; ceiling = $4. Without the Bridge fix, Gold (printed $6) is
    # rejected; with the fix, Gold ($5 effective) is still > $4, so still
    # rejected. Use Province ($8 → $7) — also rejected. Use Duchy ($5 → $4)
    # which should now be gainable.
    state.supply = {"Duchy": 8}
    pre_supply = state.supply["Duchy"]
    state.phase = "action"
    state.handle_action_phase()
    assert any(c.name == "Silver" for c in p1.exile)
    # Duchy is now gainable because Bridge brings its effective cost to $4.
    assert state.supply["Duchy"] == pre_supply - 1


def test_kiln_consumes_trigger_when_pile_empty():
    """If the next-played card has no supply pile to copy from, Kiln still
    consumes its pending charge so it cannot carry over to a later card."""
    state, p1, _ = _two_player_state()
    state.supply["Village"] = 10
    p1.actions = 5
    kiln = get_card("Kiln")
    p1.in_play.append(kiln)
    kiln.on_play(state)  # Sets kiln_pending = 1
    # Empty the Village pile and play a Village (which has no copies left).
    village_a = get_card("Village")
    state.supply["Village"] = 0
    p1.hand = [village_a, get_card("Village")]
    state.phase = "action"
    state.handle_action_phase()
    # Pending must have been consumed by the first play even though no copy
    # could be gained.
    assert getattr(p1, "kiln_pending", 0) == 0


def _kingdom_state(names):
    ai1 = ChooseFirstActionAI()
    ai2 = ChooseFirstActionAI()
    state = GameState(players=[])
    state.initialize_game([ai1, ai2], [get_card(n) for n in names])
    return state, state.players[0], state.players[1]


def test_cavalry_and_livery_register_horse_pile_at_setup():
    for name in ("Cavalry", "Livery"):
        state, _, _ = _kingdom_state([name])
        assert state.supply.get("Horse") == 30, name
        assert "Horse" in state.non_supply_pile_names


def test_journeyman_and_livery_are_terminal():
    assert get_card("Journeyman").stats.actions == 0
    assert get_card("Livery").stats.actions == 0


def test_cardinal_exiles_exactly_one_of_two_eligible_cards():
    state, p1, p2 = _two_player_state()
    p2.deck = [get_card("Gold"), get_card("Silver")]  # Silver on top
    p2.discard = []
    p1.actions = 1
    p1.hand = [get_card("Cardinal")]
    state.phase = "action"
    state.handle_action_phase()
    assert [c.name for c in p2.exile] == ["Silver"]
    assert [c.name for c in p2.discard] == ["Gold"]
    assert p1.coins == 2


class _CavalryBuyerAI(ChooseFirstActionAI):
    """Plays every Treasure and buys one Cavalry."""

    def choose_treasure(self, state, choices):
        for ch in choices:
            if ch is not None:
                return ch
        return None

    def choose_buy(self, state, choices):
        for ch in choices:
            if ch is not None and ch.name == "Cavalry":
                return ch
        return None


def test_buying_cavalry_returns_to_action_phase_and_plays_actions():
    state = GameState(players=[])
    state.initialize_game([_CavalryBuyerAI(), _CavalryBuyerAI()], [get_card("Cavalry")])
    p1 = state.players[0]
    p1.hand = [get_card("Gold"), get_card("Gold")]
    p1.deck = [get_card("Copper"), get_card("Horse")]  # Horse drawn first
    p1.discard = []
    p1.actions = 1
    p1.buys = 1
    state.phase = "action"
    state.handle_action_phase()
    state.handle_treasure_phase()
    assert p1.coins == 6
    state.handle_buy_phase()
    # Cavalry bought ($4, leaving $2) and drew Horse + Copper. The turn went
    # back to the Action phase: the Horse was played (back to its pile) and
    # drew the reshuffled Cavalry, which was played and gained two Horses.
    # The fresh Treasure phase then played the Copper.
    assert any(c.name == "Cavalry" for c in p1.in_play)
    assert "Horse" not in {c.name for c in p1.hand}
    assert state.supply["Horse"] == 29
    assert p1.coins == 3
    assert state.phase == "night"


def test_journeyman_stops_when_fewer_than_three_non_named_cards_remain(monkeypatch):
    state, p1, _ = _two_player_state()
    p1.deck = [get_card("Copper")]
    p1.discard = [get_card("Silver"), get_card("Gold")]
    p1.hand = [get_card("Journeyman")]
    p1.actions = 1
    state.phase = "action"

    # Make the reshuffle deterministic. The named Copper must remain set aside
    # while Silver and Gold are revealed; putting it straight into the discard
    # pile would allow it to be shuffled back into the deck.
    def reverse_discard_into_deck():
        p1.deck.extend(reversed(p1.discard))
        p1.discard.clear()

    monkeypatch.setattr(p1, "shuffle_discard_into_deck", reverse_discard_into_deck)

    # Names Copper (no Estates left anywhere); only two non-Copper cards exist.
    state.handle_action_phase()
    assert [c.name for c in p1.hand] == ["Silver", "Gold"]
    assert [c.name for c in p1.discard] == ["Copper"]
    assert p1.deck == []


def test_falconer_chain_through_trail_gain():
    """Falconer gains a Trail to hand; Trail (Action-Reaction, 2 types) plays
    itself on gain and its gain fires the next Falconer in hand."""
    from dominion.ai.genetic_ai import GeneticAI
    from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule

    strat = EnhancedStrategy()
    strat.gain_priority = [PriorityRule("Trail")]
    strat.action_priority = [PriorityRule("Trail"), PriorityRule("Falconer")]
    ai = GeneticAI(strat)
    state = GameState(players=[])
    state.initialize_game([ai, ChooseFirstActionAI()], [get_card("Trail"), get_card("Falconer")])
    p1 = state.players[0]
    p1.deck = [get_card("Copper") for _ in range(10)]
    p1.hand = [get_card("Falconer"), get_card("Falconer")]
    p1.actions = 1
    state.phase = "action"
    state.handle_action_phase()
    # Both Falconers played (the second via the reaction), both Trails played.
    assert sum(1 for c in p1.in_play if c.name == "Falconer") == 2
    assert sum(1 for c in p1.in_play if c.name == "Trail") == 2
    assert state.supply["Trail"] == 8
    # Each Trail drew a card: hand is the two drawn Coppers.
    assert [c.name for c in p1.hand] == ["Copper", "Copper"]


def test_off_turn_falconer_gaining_messenger_does_not_distribute():
    """A Falconer played in reaction during another player's Buy phase is not
    in its owner's Buy phase, so a Messenger it gains must not hand every
    player a card. ``turn_player`` stays the turn player during the reaction."""
    state, p1, p2 = _two_player_state([get_card("Falconer"), get_card("Messenger")])
    state.current_player_index = 0
    state.phase = "buy"
    seen_turn_players = []

    class _MessengerAI(ChooseFirstActionAI):
        def choose_buy(self, state, choices):
            seen_turn_players.append(state.turn_player)
            return next((c for c in choices if c is not None and c.name == "Messenger"), None)

    p2.ai = _MessengerAI()
    p2.hand = [get_card("Falconer")]
    p2.cards_gained_this_buy_phase = 0
    p1.discard, p2.discard = [], []
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))

    assert seen_turn_players == [p1]
    assert state.turn_player is p1 and state.current_player is p1
    assert [c.name for c in p2.hand] == ["Messenger"]
    # No Messenger distribution: p1 only has the Falconer it gained.
    assert [c.name for c in p1.discard] == ["Falconer"]
    assert p2.discard == []


def test_own_turn_falconer_gaining_messenger_is_not_first_buy_phase_gain():
    """The turn player buys a 2-type card and reacts with a Falconer from
    hand that gains Messenger. The bought card was already the first gain of
    the Buy phase, so Messenger's on-gain must not distribute; ``gain_card``
    counts the triggering gain before the Falconer reaction resolves."""
    state, p1, p2 = _two_player_state([get_card("Falconer"), get_card("Messenger")])
    state.current_player_index = 0
    state.phase = "buy"

    class _MessengerAI(ChooseFirstActionAI):
        def choose_buy(self, state, choices):
            return next((c for c in choices if c is not None and c.name == "Messenger"), None)

    p1.ai = _MessengerAI()
    p1.hand = [get_card("Falconer")]
    p1.cards_gained_this_buy_phase = 0
    p1.discard, p2.discard = [], []
    messengers_before = state.supply["Messenger"]
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))

    assert [c.name for c in p1.hand] == ["Messenger"]
    assert [c.name for c in p1.discard] == ["Falconer"]
    assert p2.discard == []
    assert state.supply["Messenger"] == messengers_before - 1
    assert p1.cards_gained_this_buy_phase == 2


def _charlatan_state():
    state, p1, p2 = _two_player_state(extra_kingdom=[get_card("Charlatan")])
    state.supply.setdefault("Charlatan", 10)
    assert state.charlatan_curse_active()
    return state, p1, p2


def test_falconer_reacts_to_curse_gain_under_charlatan():
    """With Charlatan in the kingdom a Curse is Curse-Treasure (2 types)."""
    state, p1, p2 = _charlatan_state()
    falconer = get_card("Falconer")
    p2.hand = [falconer]
    state.supply["Curse"] -= 1
    state.gain_card(p1, get_card("Curse"))
    assert falconer in p2.in_play


def test_secluded_shrine_fires_on_curse_gain_under_charlatan():
    state, p1, _ = _charlatan_state()
    shrine = get_card("Secluded Shrine")
    p1.hand = [get_card("Estate"), get_card("Estate")]
    p1.in_play.append(shrine)
    state.current_player_index = 0
    shrine.on_play(state)
    assert shrine.shrine_armed
    state.supply["Curse"] -= 1
    state.gain_card(p1, get_card("Curse"))
    assert not shrine.shrine_armed


def test_falconer_reacts_to_treasure_gain_under_enlightenment():
    """Enlightenment makes Treasures Actions too, so a gained Gold has two
    live types and opens a Falconer reaction."""
    from dominion.prophecies import get_prophecy

    state, p1, p2 = _two_player_state()
    state.prophecy = get_prophecy("Enlightenment")
    state.sun_tokens = 0
    if hasattr(state.prophecy, "activate"):
        state.prophecy.activate(state)
    assert state.prophecy.is_active
    falconer = get_card("Falconer")
    p2.hand = [falconer]
    state.supply["Gold"] -= 1
    state.gain_card(p1, get_card("Gold"))
    assert falconer in p2.in_play


def test_daimyo_charge_replays_a_reacting_falconer():
    from dominion.ai.genetic_ai import GeneticAI
    from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule

    strat = EnhancedStrategy()
    strat.gain_priority = [PriorityRule("Silver")]
    ai = GeneticAI(strat)
    state = GameState(players=[])
    state.initialize_game([ai, ChooseFirstActionAI()], [get_card("Falconer"), get_card("Daimyo")])
    p1 = state.players[0]
    p1.deck = [get_card("Copper") for _ in range(10)]
    falconer = get_card("Falconer")
    p1.hand = [falconer]
    p1.daimyo_pending = 1
    state.current_player_index = 0
    state.phase = "buy"
    # p1 gains a 2-type card in its own Buy phase -> its Falconer reacts,
    # and the pending Daimyo charge replays it: two Silvers gained to hand.
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))
    assert p1.daimyo_pending == 0
    assert sum(1 for c in p1.hand if c.name == "Silver") == 2


def test_falconer_reacts_to_plus_coin_action_gain_under_capitalism():
    """Capitalism makes +$ Actions Treasures on its owner's turn, so a
    gained Market has two live types and opens a Falconer reaction."""
    from dominion.projects import get_project

    state, p1, p2 = _two_player_state(extra_kingdom=[get_card("Market")])
    state.supply.setdefault("Market", 10)
    p1.projects.append(get_project("Capitalism"))
    state.current_player_index = 0
    falconer = get_card("Falconer")
    p2.hand = [falconer]
    state.supply["Market"] -= 1
    state.gain_card(p1, get_card("Market"))
    assert falconer in p2.in_play


def test_daimyo_charge_is_reserved_for_the_first_reacting_falconer():
    """Falconer -> Trail -> nested Falconer: the pending Daimyo charge belongs
    to the first (outer) Falconer play, not the nested one."""
    from dominion.ai.genetic_ai import GeneticAI
    from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule

    plays = []

    class _Trace(EnhancedStrategy):
        def choose_gain(self, state, player, choices):
            trail = next((c for c in choices if c is not None and c.name == "Trail"), None)
            if trail is not None:
                plays.append(len([c for c in player.in_play if c.name == "Falconer"]))
            return trail

    strat = _Trace()
    strat.action_priority = [PriorityRule("Trail"), PriorityRule("Falconer")]
    ai = GeneticAI(strat)
    state = GameState(players=[])
    state.initialize_game([ai, ChooseFirstActionAI()], [get_card("Falconer"), get_card("Trail"), get_card("Daimyo")])
    p1 = state.players[0]
    p1.deck = [get_card("Copper") for _ in range(10)]
    p1.hand = [get_card("Falconer"), get_card("Falconer")]
    p1.daimyo_pending = 1
    state.current_player_index = 0
    state.phase = "buy"
    trails_before = state.supply["Trail"]
    state.supply["Falconer"] -= 1
    state.gain_card(p1, get_card("Falconer"))
    # Outer Falconer, nested Falconer (via the Trail gain), then the outer
    # Falconer's Daimyo replay: three Trail gains in total.
    assert state.supply["Trail"] == trails_before - 3
    assert p1.daimyo_pending == 0
    # The replay (third Trail gain) happens with both Falconers already in play.
    assert plays == [1, 2, 2]
