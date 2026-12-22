"""Exercise the finishing line through real card effects and purchase records."""

import cloudpickle
import pytest

from dominion.analysis.challenge_matches import play_matches
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.strategy.strategies.sentry_artisan import create_sentry_artisan
from dominion.strategy.strategies.sentry_artisan_butcher import (
    create_sentry_artisan_butcher,
)
from scripts.compare_multi_province import BOARD, ButcherControl, Observed, _chunk
from tests.card_conservation import inventory
from tests.test_sentry_artisan import cards
from tests.test_shared_card_tactics import make_state


@pytest.mark.parametrize(
    "labs, own, provinces, have, expected",
    [
        (1, 5, 6, False, "Laboratory"),
        (0, 5, 6, False, "Butcher"),
        (0, 5, 2, False, "Butcher"),
        (0, 5, 1, False, "Duchy"),
        (0, 5, 6, True, "Duchy"),
        (0, 10, 6, False, "Duchy"),
    ],
)
def test_artisan_takes_one_butcher_only_after_contested_labs(
    labs, own, provinces, have, expected
):
    state, player = make_state(
        create_sentry_artisan_butcher(),
        names=("Laboratory", "Butcher", "Province", "Duchy"),
    )
    state.supply.update(Laboratory=labs, Province=provinces)
    player.deck = cards(*(["Laboratory"] * own))
    if have:
        player.deck.append(get_card("Butcher"))
    player.hand = cards("Estate")
    player.actions = 1
    get_card("Artisan").play_effect(state)
    assert player.gained_cards_this_turn == [expected]
    assert player.hand[0].name == expected
    assert player.ai.choose_buy(state, cards("Butcher")) is None


@pytest.mark.parametrize(
    "hand, coffers, left, trash",
    [
        (["Artisan", "Gold", "Gold"], 0, 3, None),  # Preserve the $8 purchase.
        (["Artisan", "Gold", "Gold"], 0, 1, "Artisan"),
        (["Sentry", "Copper"], 0, 4, None),  # $2 in Coffers cannot upgrade Sentry.
        (["Sentry", "Gold"], 0, 4, "Gold"),
        (["Sentry", "Gold"], 1, 4, "Sentry"),
        (["Gold", "Gold", "Gold"], 0, 4, None),  # Losing Gold also costs its $3.
        (["Gold", "Gold", "Gold", "Silver"], 0, 4, "Gold"),
        (["Artisan", "Sentry", "Laboratory", "Gold"], 1, 4, "Artisan"),
        (["Artisan"], 0, 0, None),
    ],
)
def test_butcher_spends_only_the_required_coffers(hand, coffers, left, trash):
    state, player = make_state(
        create_sentry_artisan_butcher(), names=("Province", "Silver")
    )
    state.supply["Province"] = left
    player.coin_tokens = coffers
    player.hand = cards(*hand)
    before = inventory(state)
    get_card("Butcher").play_effect(state)
    assert [c.name for c in state.trash] == ([trash] if trash else [])
    assert player.gained_cards_this_turn == (["Province"] if trash else [])
    fee = 8 - get_card(trash).cost.coins if trash else 0
    assert player.coin_tokens == coffers + 2 - fee
    assert inventory(state) == before


def test_one_buy_can_gain_two_provinces():
    plan = create_sentry_artisan_butcher()
    state, player = make_state(
        plan, names=("Laboratory", "Province", "Duchy", "Silver")
    )
    state.supply.update(Laboratory=0, Province=5)
    player.ai = Observed(plan)
    player.hand = cards("Butcher", "Artisan", "Gold", "Gold", "Silver")
    player.actions = player.buys = 1
    state.phase = "action"
    before = inventory(state)
    state.handle_action_phase()
    state.handle_treasure_phase()
    state.handle_buy_phase()
    assert player.gained_cards_this_turn == ["Province", "Province"]
    assert player.bought_this_turn == ["Province"]
    assert inventory(state) == before
    stats = player.ai.metrics()
    assert stats["double_gain_turns"] == stats["upgrade_and_buy_turns"] == 1
    assert stats["double_buy_turns"] == 0
    assert stats["Artisan to Province"] == 1


def test_copper_control_spends_both_coffers_and_gains_to_discard():
    state, player = make_state(
        ButcherControl(early=True, copper=True), names=("Candlestick Maker", "Province")
    )
    player.hand = cards("Copper", "Artisan")
    get_card("Butcher").play_effect(state)
    assert state.trash[0].name == "Copper"
    assert player.discard[0].name == "Candlestick Maker"
    assert player.coin_tokens == 0


def test_observer_matches_standard_paired_games():
    matchup = (create_sentry_artisan_butcher(), create_sentry_artisan())
    seed = 532000000
    with StrategyBattle(
        board_config=load_board(BOARD), workers=1, log_frequency=0
    ) as battle:
        (match,) = play_matches(battle, [matchup], first_seed=seed, pairs=4)
    shares, counts = _chunk((cloudpickle.dumps(matchup), range(seed, seed + 4)))
    assert tuple(shares) == match.shares
    assert counts["margin"] == match.margin * 8
    assert counts["province_gains"] > counts["province_buys"]


def test_export_keeps_butcher_decisions(tmp_path):
    plan = create_sentry_artisan_butcher()
    exported = save_strategy_as_python(
        plan, tmp_path / "plan.py", clean_for_publication=False
    )
    assert genome_signature(plan) == genome_signature(exported)
    assert exported.choose_trash.__func__ == plan.choose_trash.__func__


def test_throne_room_prefers_draw_then_butcher_over_artisan():
    state, player = make_state(create_sentry_artisan_butcher())
    options = cards("Butcher", "Artisan")
    assert (
        player.ai.choose_action(state, options + cards("Laboratory")).name
        == "Laboratory"
    )
    assert player.ai.choose_action(state, options).name == "Butcher"
    state._choosing_main_action_phase = True
    player.actions = 2
    assert player.ai.choose_action(state, options).name == "Artisan"
    player.actions = 1
    assert player.ai.choose_action(state, options).name == "Butcher"


def test_observer_counts_two_real_purchases_once():
    plan = create_sentry_artisan_butcher()
    state, player = make_state(
        plan, names=("Laboratory", "Province", "Duchy", "Silver")
    )
    state.supply.update(Laboratory=0, Province=5)
    player.ai = Observed(plan)
    player.coins = 16
    player.buys = 2
    state.phase = "buy"
    state.handle_buy_phase()
    assert player.bought_this_turn == ["Province", "Province"]
    stats = player.ai.metrics()
    assert stats["double_gain_turns"] == stats["double_buy_turns"] == 1
    assert stats["upgrade_and_buy_turns"] == 0
