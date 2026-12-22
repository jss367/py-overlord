"""Rules for durations that wait across turns, including repeated and off-turn plays."""

import copy

import pytest

from dominion.cards.plunder import LOOT_CARD_NAMES
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from dominion.ways.camel import WayOfTheCamel
from tests.utils import DummyAI


def game(**supply):
    state = GameState([PlayerState(DummyAI()), PlayerState(DummyAI())], supply=supply)
    state.log_callback = lambda *_: None
    state.phase = "action"
    return state, *state.players


def play(state, name):
    card = get_card(name)
    state.current_player.in_play.append(card)
    card.on_play(state)
    return card


def loot(player):
    return [c for c in player.all_cards() if c.name in LOOT_CARD_NAMES]


def test_abundance_waits_across_cleanup_and_only_pays_once_per_play():
    state, owner, other = game(Village=10, Silver=5)
    source = play(state, "Abundance")
    source.on_play(state)
    second = play(state, "Abundance")
    state.handle_cleanup_phase()
    state.gain_from_supply(other, "Village")
    state.handle_cleanup_phase()
    state.handle_start_phase()
    state.gain_from_supply(owner, "Silver")
    assert (owner.coins, owner.buys) == (0, 1)
    assert owner.in_play == [source, second]
    assert owner.duration == [source, source, second]
    state.gain_from_supply(owner, "Village")
    state.gain_from_supply(owner, "Village")
    assert (owner.coins, owner.buys) == (9, 4)
    assert not owner.duration
    assert not loot(owner)
    state.handle_cleanup_phase()
    assert not owner.in_play


def test_gain_during_another_start_instruction_releases_abundance():
    state, owner, _ = game(Village=1)
    cobbler = play(state, "Cobbler")
    owner.ai.choose_buy = lambda s, choices: choices[0]
    play(state, "Abundance")
    assert cobbler in owner.duration
    state.do_duration_phase()
    assert owner.gained_cards_this_turn == ["Village"]
    assert (owner.coins, owner.buys) == (3, 2)
    assert not owner.duration


def test_abundance_is_reserved_before_earlier_effect_gains_another_action():
    state, owner, _ = game(Village=2)
    play(state, "Abundance")
    original = get_card("Market")
    menus = []

    def during_gain(s, player):
        s.gain_from_supply(player, "Village")
        assert player.coins == 0

    original.on_gain = during_gain
    owner.ai.choose_gain_effect = lambda s, p, c, choices: (
        menus.append([effect.kind for effect in choices]) or "card_on_gain"
    )
    state.gain_card(owner, original, from_supply=False)
    assert menus == [["card_on_gain", "abundance"]]
    assert owner.coins == 3


@pytest.mark.parametrize("off_turn", [False, True])
def test_cage_returns_exact_cards_after_redraw_even_if_gained_off_turn(off_turn):
    state, owner, other = game(Estate=4)
    held = [get_card("Copper") for _ in range(5)]
    owner.hand = list(held)
    owner.ai.choose_cards_to_set_aside_for_cage = lambda s, p, hand: [
        hand[0],
        get_card("Copper"),
        *hand,
    ]
    cage = play(state, "Cage")
    assert owner.hand == held[4:]
    assert owner.count("Copper") == 5
    state.gain_from_supply(other, "Estate")
    assert cage in owner.duration
    state.do_duration_phase()
    assert owner.hand == held[4:]
    owner.deck = [get_card("Silver") for _ in range(5)]
    if off_turn:
        state.current_player_index = 1
    state.gain_from_supply(owner, "Estate")
    assert state.trash == [cage]
    assert not owner.duration
    assert owner.hand == held[4:]
    assert owner.count("Copper") == 5
    state.handle_cleanup_phase()
    assert owner.hand[-4:] == held[:4]
    assert len(owner.hand) == (5 if off_turn else 9)
    assert owner.count("Copper") == 5
    assert not owner.cage_returns


def test_replayed_and_empty_cages_release_once_without_chasing_moved_sources():
    state, owner, _ = game(Estate=2)
    first = play(state, "Cage")
    a, b = get_card("Estate"), get_card("Copper")
    owner.hand = [a]
    first.on_play(state)
    owner.hand = [b]
    moved = play(state, "Cage")
    owner.in_play.remove(moved)
    state.trash_card(owner, moved)
    empty = play(state, "Cage")
    assert owner.get_victory_points() == 1
    state.gain_from_supply(owner, "Estate")
    assert state.trash == [moved, first, empty]
    assert owner.cage_returns == [a, b]
    assert owner.get_victory_points() == 2
    state.handle_cleanup_phase()
    assert owner.hand[-2:] == [a, b]


def test_new_cage_during_gain_waits_for_later_victory():
    state, owner, _ = game(Estate=1)
    old = play(state, "Cage")
    victory = get_card("Duchy")
    new = get_card("Cage")

    def play_another(s, p):
        p.hand.append(get_card("Copper"))
        p.in_play.append(new)
        new.on_play(s)

    victory.on_gain = play_another
    state.gain_card(owner, victory, from_supply=False)
    assert state.trash == [old]
    assert owner.duration == [new]
    assert not owner.cage_returns
    state.gain_from_supply(owner, "Estate")
    assert state.trash == [old, new]
    assert len(owner.cage_returns) == 1


@pytest.mark.parametrize("gainer", [0, 1])
def test_cutthroat_uses_gain_time_cost_and_loot_does_not_retrigger(gainer):
    state, owner, opponent = game(Gold=6)
    first = play(state, "Cutthroat")
    first.on_play(state)
    state.current_player_index = 1
    play(state, "Cutthroat")
    state.do_duration_phase()
    assert not loot(owner) and not loot(opponent)
    opponent.cost_reduction = 2
    state.gain_from_supply(state.players[gainer], "Gold")
    assert not loot(owner) and not loot(opponent)
    opponent.cost_reduction = 1
    state.gain_from_supply(state.players[gainer], "Gold")
    state.gain_from_supply(state.players[gainer], "Gold")
    assert len(loot(owner)) == 2
    assert len(loot(opponent)) == 1
    assert not owner.duration and not opponent.duration
    assert state.current_player is state.turn_player is opponent


def test_cutthroat_attack_resolves_before_waiting_for_treasure():
    state, owner, opponent = game(Gold=4)
    opponent.hand = [get_card("Tunnel")] + [get_card("Copper") for _ in range(3)]
    opponent.ai.choose_cards_to_discard = lambda s, p, cards, n, **kwargs: [cards[0]]
    cut = play(state, "Cutthroat")
    assert opponent.gained_cards_this_turn == ["Gold"]
    assert owner.duration == [cut]
    assert not loot(owner)
    state.gain_from_supply(opponent, "Gold")
    assert len(loot(owner)) == 1


def test_search_waits_for_whole_supply_pile_then_trashes_once_per_source():
    state, owner, other = game(Encampment=1, Plunder=1, Horse=1, Silver=1)
    state.non_supply_pile_names.add("Horse")
    search = get_card("Search")
    owner.hand = [search]
    throne = play(state, "Throne Room")
    assert owner.coins == 4
    assert owner.duration == [search, search]
    state.handle_cleanup_phase()
    assert throne in owner.in_play and search in owner.in_play
    state.supply["Horse"] -= 1
    state.gain_card(other, get_card("Horse"))
    state.gain_from_supply(other, "Encampment")
    assert not loot(owner) and not state.trash
    state.gain_from_supply(other, "Plunder")
    assert state.trash == [search]
    assert len(loot(owner)) == 2
    assert not owner.duration
    assert state.current_player is other
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    assert throne not in owner.in_play
    state.gain_from_supply(owner, "Silver")
    assert len(loot(owner)) == 2


def test_search_gain_is_in_the_gain_menu_and_does_not_consume_charm():
    state, owner, _ = game(Silver=1, Village=2)
    play(state, "Search")
    owner.ai.choose_charm_option = lambda *_: "next_gain"
    play(state, "Charm")
    owner.ai.choose_free_gain = lambda s, p, cs, ctx: cs[0]
    seen = []

    def order(s, p, c, choices):
        seen.append((c.name, {choice.kind for choice in choices}))
        return "search"

    owner.ai.choose_gain_effect = order
    state.gain_from_supply(owner, "Silver")
    assert seen == [("Silver", {"search", "charm"})]
    assert owner.gained_cards_this_turn[0] == "Silver"
    assert owner.count("Village") == 1
    assert len(loot(owner)) == 1


@pytest.mark.parametrize("method", ["exile", "take", "purchase", "legacy_gain"])
def test_search_catches_removals_with_or_without_a_gain(method):
    state, owner, other = game(Gold=1, Silver=5, Copper=5)
    search = play(state, "Search")
    state.current_player_index = 1
    if method == "exile":
        WayOfTheCamel().apply(state, get_card("Village"))
        assert not other.gained_cards_this_turn
    elif method == "take":
        state.take_top_supply_card("Gold")
    elif method == "purchase":
        other.coins = 6
        state._commit_buy(other, get_card("Gold"))
    else:
        play(state, "Treasure Trove")
    assert state.trash == [search]
    assert len(loot(owner)) == 1
    assert state.current_player is state.turn_player is other


def test_search_only_consumes_a_supply_removal_even_if_returned_by_trader():
    state, owner, _ = game(Gold=1, Silver=5)
    play(state, "Search")
    state.gain_card(owner, get_card("Gold"), from_supply=False)
    assert not loot(owner)
    owner.hand = [get_card("Trader")]
    owner.ai.should_reveal_trader = lambda s, p, c, **kw: c.name == "Gold"
    state.gain_from_supply(owner, "Gold")
    assert state.supply["Gold"] == 1
    assert len(loot(owner)) == 1


def test_virtual_search_and_multiple_owners_survive_cloning():
    state, p1, p2 = game(Village=1)
    command = get_card("Overlord")
    p1.in_play.append(command)
    state.play_supply_action(p1, command, get_card("Search"))
    state.current_player_index = 1
    physical = play(state, "Search")
    clone = copy.deepcopy(state)
    clone.gain_from_supply(clone.current_player, "Village")
    assert [c.name for c in clone.trash] == ["Search"]
    assert [len(loot(p)) for p in clone.players] == [1, 1]
    assert not state.trash and physical in p2.in_play
    assert not loot(p1) and not loot(p2)
    state.gain_from_supply(p2, "Village")
    assert state.trash == [physical]
    assert p1.count("Search") == 0
    assert len(loot(p1)) == len(loot(p2)) == 1


@pytest.mark.parametrize(
    "multiplier,plays", [("Crown", 2), ("Coronet", 2), ("King's Cache", 3)]
)
def test_treasure_multipliers_stay_with_abundance_until_it_pays(multiplier, plays):
    state, owner, _ = game(Village=2)
    state.phase = "treasure"
    abundance = get_card("Abundance")
    owner.hand = [abundance]
    owner.ai.choose_treasure = lambda s, cards: cards[0]
    source = play(state, multiplier)
    assert owner.duration == [abundance] * plays
    state.handle_cleanup_phase()
    assert source in owner.in_play
    state.handle_cleanup_phase()
    state.handle_start_phase()
    state.gain_from_supply(owner, "Village")
    assert (owner.buys, owner.coins) == (plays + 1, 3 * plays)
    state.handle_cleanup_phase()
    assert not owner.in_play


@pytest.mark.parametrize("multiplier", ["Crown", "Coronet"])
def test_action_multipliers_stay_with_cutthroat(multiplier):
    state, owner, other = game(Gold=3)
    cut = get_card("Cutthroat")
    owner.hand = [cut]
    owner.ai.choose_action = lambda s, cards: cards[0]
    source = play(state, multiplier)
    state.handle_cleanup_phase()
    assert source in owner.in_play
    state.gain_from_supply(other, "Gold")
    assert len(loot(owner)) == 2
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    assert not owner.in_play


def test_reap_is_both_a_gold_gain_and_a_possible_pile_depletion():
    from dominion.events.registry import get_event

    state, owner, other = game(Gold=1)
    search = play(state, "Search")
    play(state, "Cutthroat")
    state.current_player_index = 1
    get_event("Reap").on_buy(state, other)
    assert other.gained_cards_this_turn == ["Gold"]
    assert other.count("Gold") == 1 and other.reap_set_aside
    assert state.trash == [search]
    assert len(loot(owner)) == 2
    state.handle_start_phase()
    assert not other.reap_set_aside
    assert other.count("Gold") == 1 and other.coins == 3


def test_nested_treasure_multipliers_release_only_after_last_target():
    state, owner, _ = game(Village=3, Estate=2)
    state.phase = "treasure"
    crown, abundance, cage = map(get_card, ("Crown", "Abundance", "Cage"))
    owner.hand = [crown, abundance, cage]
    owner.ai.choose_treasure = lambda s, choices: choices[0]
    cache = play(state, "King's Cache")
    assert owner.duration == [abundance, abundance, cage, cage]
    state.handle_cleanup_phase()
    assert set(owner.in_play) == {cache, crown, abundance, cage}
    state.handle_cleanup_phase()
    state.handle_start_phase()
    state.gain_from_supply(owner, "Village")
    assert owner.coins == 6 and owner.buys == 3
    state.handle_cleanup_phase()
    assert set(owner.in_play) == {cache, crown, cage}
    state.handle_cleanup_phase()
    state.gain_from_supply(owner, "Estate")
    assert state.trash == [cage]
    state.handle_cleanup_phase()
    assert not owner.in_play


@pytest.mark.parametrize("name", ["Crown", "Coronet", "King's Cache"])
def test_moved_duration_does_not_leave_multiplier_in_play_or_cancel_its_effect(name):
    state, owner, _ = game(Village=2)
    state.phase = "treasure"
    owner.hand = [get_card("Abundance")]
    target = owner.hand[0]
    owner.ai.choose_treasure = lambda s, cs: cs[0]
    source = play(state, name)
    owner.in_play.remove(target)
    state.trash_card(owner, target)
    state.handle_cleanup_phase()
    assert source not in owner.in_play and not owner.count("Abundance")
    state.handle_cleanup_phase()
    state.handle_start_phase()
    state.gain_from_supply(owner, "Village")
    assert owner.coins == (9 if name == "King's Cache" else 6)
    assert (
        state.trash == [target] and not owner.duration and not owner.count("Abundance")
    )


def test_replayed_inherited_search_keeps_estate_and_crown_until_pile_empties():
    state, owner, other = game(Village=1)
    owner.inherited_action_name = "Search"
    owner.inherited_action = get_card("Search")
    estate = get_card("Estate")
    owner.hand = [estate]
    owner.ai.choose_action = lambda s, choices: choices[0]
    crown = play(state, "Crown")
    assert owner.coins == 4
    state.handle_cleanup_phase()
    assert set(owner.in_play) == {estate, crown}
    state.gain_from_supply(other, "Village")
    assert not state.trash and len(loot(owner)) == 2
    assert owner.count("Search") == 1 and owner.count("Estate") == 1
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    assert not owner.in_play and not owner.duration


def test_inherited_crown_keeps_only_the_estate_that_replayed_the_duration():
    state, owner, other = game(Gold=2)
    owner.inherited_action_name = "Crown"
    owner.inherited_action = get_card("Crown")
    first, second = get_card("Estate"), get_card("Estate")
    owner.in_play = [first, second]
    owner.ai.choose_action = lambda s, choices: choices[0]
    cut = get_card("Cutthroat")
    owner.hand = [cut]
    state.play_action_indirectly(owner, first)
    owner.hand = [get_card("Smithy")]
    state.play_action_indirectly(owner, second)
    state.handle_cleanup_phase()
    assert set(owner.in_play) == {first, cut}
    state.gain_from_supply(other, "Gold")
    assert len(loot(owner)) == 2
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    assert not owner.in_play
