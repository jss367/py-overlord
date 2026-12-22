"""Printed effects, independently of the stats consumed by the simulator.

See docs/simulator-audit.md for editions, pages and scope. Use full on_play
rather than testing play_effect alone, which misses automatic resource awards.
"""

import pytest

from dominion.cards.base_card import CardCost, CardStats
from dominion.cards.registry import get_card
from dominion.game.invariants import CardConservation, check_resources
from dominion.game.player_state import PlayerState
from dominion.strategy.strategy_loader import StrategyLoader
from tests.test_shared_card_tactics import make_state
from tests.utils import DummyAI


def test_resource_check_allows_a_minus_coin_token_at_start_of_turn():
    state, player = make_state()
    player.coins = 0
    player.take_minus_coin_token()
    state.handle_start_phase()
    assert player.coins == -1
    check_resources(state)
    player.coins = -2
    with pytest.raises(AssertionError, match="negative coins"):
        check_resources(state)


@pytest.mark.parametrize("name,price,types,stats", [
    ("Inn", 5, {"action"}, CardStats(cards=2, actions=2)),
    ("Patrol", 5, {"action"}, CardStats(cards=3)),
    ("Patrician", 2, {"action"}, CardStats(cards=1, actions=1)),
    ("Emporium", 5, {"action"}, CardStats(cards=1, actions=1, coins=1)),
    ("Taskmaster", 3, {"action", "duration"}, CardStats(actions=1, coins=1)),
    ("Torturer", 5, {"action", "attack"}, CardStats(cards=3)),
    ("Platinum", 9, {"treasure"}, CardStats(coins=5)),
    ("Colony", 11, {"victory"}, CardStats(vp=10)),
])
def test_printed_instructions(name, price, types, stats):
    card = get_card(name)
    assert card.cost == CardCost(price)
    assert {t.value for t in card.types} == types
    assert card.stats == stats


@pytest.mark.parametrize("name,draw,actions,coins", [
    ("Patrol", 3, 0, 0), ("Torturer", 3, 0, 0), ("Inn", 0, 2, 0),
    ("Taskmaster", 0, 1, 1), ("Emporium", 1, 1, 1), ("Patrician", 1, 1, 0),
    ("Platinum", 0, 0, 5), ("Smithy", 3, 0, 0), ("Laboratory", 2, 1, 0),
])
def test_resource_budget_with_plain_copper_deck(name, draw, actions, coins):
    state, p = make_state()
    p.in_play = [get_card(name)]
    p.actions = 0
    with CardConservation(state, seed=17).step(state, name):
        p.in_play[0].on_play(state)
    assert (len(p.hand), p.actions, p.coins, p.buys) == (draw, actions, coins, 1)
    assert len(p.discard) == (2 if name == "Inn" else 0)
    assert not p.gained_cards_this_turn


@pytest.mark.parametrize("pick", [True, False])
def test_inn_selects_only_real_actions_from_discard(pick):
    state, p = make_state(names=("Inn",))
    first, second, treasure = get_card("Smithy"), get_card("Smithy"), get_card("Copper")
    p.discard = [first, second, treasure]
    def select(state, player, actions):
        assert actions[:2] == [first, second] and actions[-1].name == "Inn"
        return [first, first, get_card("Smithy"), treasure] if pick else []
    p.ai.strategy.choose_inn_actions = select
    with CardConservation(state, seed=5).step(state, "gain Inn"):
        inn = state.gain_from_supply(p, "Inn")
    assert p.discard == ([second, treasure, inn] if pick else [first, second, treasure, inn])
    assert (first in p.deck) == pick
    # The gained Inn never left the discard, so gain reactions can still move it.
    assert state.gain_is_movable(p, inn)


@pytest.mark.parametrize("live_price,expected", [(4, False), (5, True)])
def test_patrician_shuffles_to_reveal_at_current_price(live_price, expected):
    state, p = make_state()
    p.deck = [get_card("Copper")]
    card = get_card("Gold")
    p.discard = [card]
    p.cost_reduction = 6 - live_price
    get_card("Patrician").on_play(state)
    assert not p.discard
    assert (card in p.hand) == expected
    assert (p.deck == [card]) != expected


@pytest.mark.parametrize("players", [2, 3, 4])
def test_split_pile_and_prosperity_counts(players):
    state, p = make_state()
    state.players.extend(PlayerState(DummyAI()) for _ in range(players - 1))
    state.setup_supply([get_card(n) for n in ("Patrician", "Colony", "Platinum")])
    assert state.supply["Patrician"] == state.supply["Emporium"] == 5
    assert state.supply["Colony"] == (8 if players == 2 else 12)
    assert state.supply["Platinum"] == 12
    assert not get_card("Emporium").may_be_gained(state)
    assert get_card("Colony").get_victory_points(p) == 10
    state.supply["Colony"] = 0
    assert state._normal_game_end_reached()


@pytest.mark.parametrize("actions", [4, 5, 6])
def test_emporium_grants_points_only_at_gain_with_five_actions(actions):
    state, p = make_state(names=("Emporium",))
    p.in_play = [get_card("Village") for _ in range(actions - 1)] + [get_card("Taskmaster")]
    p.duration = [p.in_play[-1]]
    p.actions_played = 10
    state.gain_from_supply(p, "Emporium")
    assert p.vp_tokens == (2 if actions >= 5 else 0)
    assert p.get_victory_points() == p.vp_tokens


@pytest.mark.parametrize("name,discount,carry", [
    ("Gold", 1, True), ("Gold", 0, False), ("Duchy", 1, False),
    ("Duchy", 0, True), ("University", 0, False),
])
def test_taskmaster_only_retains_plays_before_a_qualifying_gain(name, discount, carry):
    state, p = make_state(names=("Province", "Copper", "Duchy", name))
    early, late = get_card("Taskmaster"), get_card("Taskmaster")
    p.in_play = [early, late]
    early.on_play(state)
    p.cost_reduction = discount
    state.gain_from_supply(p, name)
    p.cost_reduction = 0
    late.on_play(state)
    state.handle_cleanup_phase()
    assert p.duration == ([early] if carry else [])
    assert late not in p.in_play
    state.handle_start_phase()
    assert (p.actions, p.coins) == (1 + carry, int(carry))
    state.handle_cleanup_phase()
    assert not p.duration
    assert early not in p.in_play


def test_taskmaster_qualifies_on_a_five_cost_treasure_gained_with_thief():
    state, p = make_state()
    target = PlayerState(DummyAI())
    state.players.append(target)
    relic = get_card("Relic")
    target.deck = [get_card("Estate"), relic]
    p.ai.should_gain_thief_treasure = lambda *_: True
    taskmaster, thief = get_card("Taskmaster"), get_card("Thief")
    p.in_play = [taskmaster, thief]
    taskmaster.on_play(state)
    thief.on_play(state)
    assert relic in p.discard
    state.handle_cleanup_phase()
    assert p.duration == [taskmaster]
    assert state.current_player is target
    state.handle_start_phase()
    state.handle_cleanup_phase()
    assert state.current_player is p
    state.handle_start_phase()
    assert (p.actions, p.coins) == (2, 1)


@pytest.mark.parametrize("zone", ["hand", "in_play"])
def test_taskmaster_waits_for_friendly_cleanup_gains(zone):
    state, p = make_state(names=("Province", "Copper", "Market"))
    state.pile_traits["Market"] = "Friendly"
    card, throne = get_card("Taskmaster"), get_card("Throne Room")
    throne.duration_targets = [card]
    p.in_play = [throne, card]
    card.on_play(state)
    card.on_play(state)
    getattr(p, zone).append(get_card("Market"))

    state.handle_cleanup_phase()
    assert state.supply["Market"] == 9
    assert p.duration == [card, card]
    assert p.in_play == [throne, card]
    state.handle_start_phase()
    assert (p.actions, p.coins) == (3, 2)
    state.handle_cleanup_phase()
    assert not p.duration and not p.in_play
    assert not throne.duration_targets


def test_patrol_and_torturer_full_resolutions():
    state, p = make_state(names=("Curse",))
    target = PlayerState(DummyAI())
    state.players.append(target)
    p.deck = [get_card(n) for n in ("Silver", "Estate", "Curse", "Gold", "Copper", "Copper", "Copper")]
    get_card("Patrol").on_play(state)
    assert sorted(c.name for c in p.hand) == ["Copper"] * 3 + ["Curse", "Estate"]
    target.ai.choose_torturer_attack = lambda *_: False
    get_card("Torturer").on_play(state)
    assert [c.name for c in target.hand] == ["Curse"]
    assert not target.discard and state.supply["Curse"] == 9


def test_smithy_control_uses_the_real_province_count_and_consistent_aliases():
    loader = StrategyLoader()
    players = [loader.get_strategy(n) for n in ("Big Money Smithy", "big_money_smithy", "BigMoneySmithy")]
    assert len({type(s) for s in players}) == 1
    state, p = make_state(names=("Province",))
    choices = [get_card(n) for n in ("Duchy", "Estate", "Smithy", "Silver", "Gold")]
    for left, coins, purchase in [(8, 4, "Smithy"), (6, 6, "Gold"), (4, 6, "Duchy"), (2, 4, "Estate")]:
        state.supply["Province"] = left
        p.coins = coins
        assert players[0].choose_gain(state, p, [c for c in choices if c.cost.coins <= coins]).name == purchase


def test_artisan_can_gain_discounted_gold_to_hand_and_topdeck_another_card():
    state, p = make_state(names=("Gold", "Province", "Alchemist"))
    junk = get_card("Estate")
    p.hand = [junk]
    p.cost_reduction = 1
    p.ai.choose_card_to_topdeck_from_hand = lambda *a, **k: junk
    get_card("Artisan").on_play(state)
    assert [c.name for c in p.hand] == ["Gold"]
    assert p.deck[-1] is junk
    assert p.gained_cards_this_turn == ["Gold"]


def test_taskmaster_retains_each_qualified_play_across_an_opponents_turn():
    state, p = make_state(names=("Province", "Copper", "Duchy"))
    other = PlayerState(DummyAI())
    state.players.append(other)
    card = get_card("Taskmaster")
    p.in_play = [card]
    card.on_play(state)
    card.on_play(state)
    state.gain_from_supply(p, "Duchy")
    state.handle_cleanup_phase()
    assert state.current_player is other
    state.handle_start_phase()
    state.handle_cleanup_phase()
    assert state.current_player is p
    state.handle_start_phase()
    assert (p.actions, p.coins) == (3, 2)
    state.handle_cleanup_phase()
    assert not p.duration and card not in p.in_play
