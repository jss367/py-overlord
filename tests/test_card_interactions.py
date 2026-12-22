"""Cross-card regressions from the rules audit."""

import copy

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from tests.utils import DummyAI


def game(players=2, **supply):
    state = GameState([PlayerState(DummyAI()) for _ in range(players)], supply=supply)
    state.phase = "action"
    state.log_callback = lambda *_: None
    return state, *state.players


def play(state, name):
    card = get_card(name)
    state.current_player.in_play.append(card)
    card.on_play(state)
    return card


def test_gatekeeper_keeps_only_the_marks_that_passed_each_attack():
    state, first, second, target = game(3, Village=4, Silver=5)
    target.hand = [get_card("Moat")]
    first_gate = play(state, "Gatekeeper")
    assert (target.gatekeeper_attacks, second.gatekeeper_attacks) == (0, 1)
    target.hand.clear()
    first_gate.on_play(state)
    state.current_player_index = 1
    play(state, "Gatekeeper")
    assert (first.gatekeeper_attacks, target.gatekeeper_attacks) == (1, 2)
    state.current_player_index = 0
    state.do_duration_phase()
    assert first.coins == 6 and not first.duration
    assert second.gatekeeper_attacks == 0 and target.gatekeeper_attacks == 1
    assert state.gain_from_supply(target, "Village") in target.exile
    state.current_player_index = 1
    state.do_duration_phase()
    assert second.coins == 3
    assert target.gatekeeper_attacks == first.gatekeeper_attacks == 0
    assert state.gain_from_supply(target, "Silver") in target.discard


@pytest.mark.parametrize("silver", [0, 1, 2, 4])
def test_beggar_reacts_before_gatekeeper_even_with_moat(silver):
    state, attacker, target = game(Silver=silver)
    moat = get_card("Moat")
    target.hand = [moat, get_card("Beggar"), get_card("Beggar")]
    target.ai.should_discard_beggar = lambda s, p, a, card: (
        a is attacker and card.name == "Gatekeeper"
    )
    play(state, "Gatekeeper")
    assert target.hand == [moat] and not target.gatekeeper_attacks
    assert [c.name for c in target.deck] == ["Silver"] * ((silver + 1) // 2)
    assert sum(c.name == "Silver" for c in target.discard) == silver // 2
    assert sum(c.name == "Beggar" for c in target.discard) == 2
    assert state.supply["Silver"] == 0


def test_beggar_can_decline_and_does_not_prevent_attack():
    state, _, target = game(Silver=3)
    target.hand = [get_card("Beggar")]
    target.ai.should_discard_beggar = lambda *_: False
    play(state, "Gatekeeper")
    assert target.hand[0].name == "Beggar" and state.supply["Silver"] == 3
    assert target.gatekeeper_attacks == 1


def test_trackers_cover_their_own_boon_and_later_gains_then_expire():
    state, player, other = game(Silver=5, Gold=2, Estate=2)
    calls = []
    player.ai.should_topdeck_with_tracker = lambda s, p, c: (
        calls.append(c.name) or c.name == "Silver"
    )
    state.receive_boon = lambda p: state.gain_from_supply(p, "Silver")
    tracker = play(state, "Tracker")
    assert [c.name for c in player.deck] == ["Silver"]
    player.in_play.remove(tracker)
    state.trash_card(player, tracker)
    assert state.gain_from_supply(player, "Estate") in player.discard
    assert state.gain_from_supply(other, "Silver") in other.discard
    assert (
        state.gain_from_supply(player, "Silver", destination="hand") is player.deck[-1]
    )
    assert calls == ["Silver", "Estate", "Silver"]
    player.gatekeeper_attacks = 1
    assert state.gain_from_supply(player, "Gold") in player.exile
    player.gatekeeper_attacks = 0
    state.handle_cleanup_phase()
    assert state.gain_from_supply(player, "Silver") in player.discard
    assert len(calls) == 3


@pytest.mark.parametrize("reveal", [True, False])
def test_encampment_leaves_plunder_exposed_until_cleanup(reveal):
    state, player, _ = game(Encampment=0, Plunder=3)
    player.hand = [get_card("Gold")]
    player.ai.should_reveal_for_encampment = lambda *_: reveal
    encampment = play(state, "Encampment")
    assert (encampment in player.in_play) == reveal
    assert (
        player.count("Encampment") == 1
        and state.top_supply_card("Encampment") == "Plunder"
    )
    player.coins = 5
    assert "Plunder" in {c.name for c in state._get_affordable_cards(player)}
    state._commit_buy(player, get_card("Plunder"))
    state.handle_cleanup_phase()
    assert player.count("Encampment") == int(reveal)
    assert state.top_supply_card("Encampment") == (
        "Plunder" if reveal else "Encampment"
    )
    assert state.supply["Plunder"] == 2


def test_pending_encampment_prevents_false_three_pile_loss():
    state, player, _ = game(Encampment=0, Plunder=1, Estate=0, Copper=0)
    play(state, "Encampment")
    player.coins = 5
    assert not state.gain_would_lose_game(player, get_card("Plunder"))
    assert state.supply["Encampment"] == 0 and player.encampments


def test_animal_fair_as_strategy_buy_trashes_a_real_action_without_spending_money():
    state, player, _ = game(**{"Animal Fair": 2})
    strategy = EnhancedStrategy()
    strategy.gain_priority = [PriorityRule("Animal Fair")]
    strategy.choose_animal_fair_payment = lambda s, p, actions, can_pay: actions[-1]
    player.ai = GeneticAI(strategy)
    player.coins, player.coin_tokens = 1, 2
    village, smithy, estate = map(get_card, ["Village", "Smithy", "Estate"])
    player.hand = [village, smithy, estate]
    state.phase = "buy"
    assert state.get_card_cost(player, get_card("Animal Fair")) == 7
    state.handle_buy_phase()
    assert player.hand == [village, estate] and state.trash == [smithy]
    assert (
        player.coins,
        player.coin_tokens,
        player.buys,
        player.coins_spent_this_turn,
    ) == (1, 2, 0, 0)
    assert player.count("Animal Fair") == 1 and state.supply["Animal Fair"] == 1


def test_animal_fair_respects_restrictions_and_discounted_money_choice():
    state, player, _ = game(**{"Animal Fair": 1})
    assert not state._get_affordable_cards(player)
    player.hand = [get_card("Smithy")]
    for field, value in [
        ("debt", 1),
        ("banned_buys", ["Animal Fair"]),
        ("cannot_buy_actions", True),
        ("mission_no_buy_turn", True),
    ]:
        old = getattr(player, field)
        setattr(player, field, value)
        assert not state._get_affordable_cards(player)
        setattr(player, field, old)
    player.cost_reduction = 1
    player.coins = 6
    state._commit_buy(player, state._get_affordable_cards(player)[0])
    assert not state.trash and len(player.hand) == 1
    assert player.coins == 0 and player.coins_spent_this_turn == 6


def test_animal_fair_simulation_includes_loss_of_victory_action():
    state, player, other = game(**{"Animal Fair": 1, "Duchy": 0, "Copper": 0})
    player.hand = [get_card("Island")]
    other.hand = [get_card("Estate")]
    assert state.gain_would_lose_game(player, get_card("Animal Fair"))
    assert not state.trash and player.count("Island") == 1
    player.coins = 7
    assert not state.gain_would_lose_game(player, get_card("Animal Fair"))
    player.ai.choose_animal_fair_payment = lambda s, p, actions, can_pay: actions[0]
    assert state.gain_would_lose_game(player, get_card("Animal Fair"))


def test_black_market_plays_treasures_before_purchase_without_changing_phase_or_buys():
    state, player, _ = game()
    state.black_market_deck = ["Laboratory", "Witch", "Village", "Market"]
    gold, copper = get_card("Gold"), get_card("Copper")
    player.hand = [gold, copper]
    player.ai.choose_black_market_treasure = lambda s, p, cs, revealed: (
        gold if gold in cs else None
    )
    player.ai.choose_black_market_purchase = lambda s, p, cs: cs[0]
    player.ai.order_cards_for_black_market_bottom = lambda s, p, cs: [cs[1], cs[1]]
    play(state, "Black Market")
    assert state.phase == "action" and player.buys == 1
    assert player.hand == [copper] and gold in player.in_play
    assert player.coins == 0 and player.count("Laboratory") == 1
    assert player.cards_gained_this_buy_phase == 0
    assert state.black_market_deck == ["Market", "Village", "Witch"]


def test_black_market_can_buy_animal_fair_or_keep_money_when_passing():
    state, player, _ = game()
    state.black_market_deck = ["Animal Fair"]
    action = get_card("Village")
    player.hand = [action]
    play(state, "Black Market")
    assert player.count("Animal Fair") == 1 and state.trash == [action]
    assert player.coins == 2 and player.buys == 1 and not state.black_market_deck
    state.black_market_deck = ["Market"]
    player.hand = [get_card("Gold")]
    player.ai.choose_treasure = lambda s, cs: cs[0]
    player.ai.choose_black_market_purchase = lambda *_: None
    play(state, "Black Market")
    assert player.coins == 7 and state.black_market_deck == ["Market"]


def test_landing_party_counts_nested_action_before_treasure_then_resolves_next_turn():
    state, player, _ = game()
    landing = play(state, "Landing Party")
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    state.handle_start_phase()
    player.hand = [get_card("Copper")]
    player.ai.choose_treasure = lambda s, cs: cs[0]
    player.ai.choose_black_market_purchase = lambda *_: None
    state.play_action_indirectly(player, get_card("Black Market"))
    assert player.coins == 3 and landing in player.in_play
    state.handle_cleanup_phase()
    state.handle_cleanup_phase()
    state.handle_start_phase()
    clone = copy.deepcopy(state)
    clone.play_treasure_indirectly(clone.current_player, get_card("Gold"))
    assert clone.current_player.deck[-1].name == "Landing Party"
    assert landing in player.in_play and landing in player.duration
    state.play_treasure_indirectly(player, get_card("Gold"))
    assert player.deck[-1] is landing and not player.duration


def test_first_dual_type_action_qualifies_for_landing_party():
    state, player, _ = game()
    landing = get_card("Landing Party")
    player.in_play = [landing]
    player.duration = [landing]
    player.hand = [get_card("Crown"), get_card("Smithy")]
    player.deck = [get_card("Copper") for _ in range(7)]
    player.ai.choose_action = lambda s, cs: cs[0]
    state.handle_action_phase()
    assert len(player.hand) == 6 and player.deck[-1] is landing
