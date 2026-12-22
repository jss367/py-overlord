"""Exercise the generated rules through the same choices used in games."""

import pytest

from dominion.ai.gain_context import FreeGainContext
from dominion.analysis.engine_plans import compiled_engines
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import render_search_page
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from tests.test_shared_card_tactics import make_state


def test_treasure_engine_balances_reachable_gains_and_saves_bank():
    board = load_board("boards/oslo.txt")
    strategy = next(
        s for _, _, s in compiled_engines(board) if "4 Colonies" in s.description
    )
    assert strategy.protected_multipliers == ["King's Court"]
    assert strategy.balanced_gain_targets == [("Magnate", 8), ("Workers' Village", 8)]
    state, me = make_state(strategy, board.kingdom_cards)
    state.setup_card_cost_reduction = 1
    draw, village, colony = map(get_card, ["Magnate", "Workers' Village", "Colony"])
    me.deck.append(draw)
    context = FreeGainContext.build(state, me, "Anvil")
    assert strategy.choose_free_gain(state, me, [draw, village], context) is village
    bank, copper = map(get_card, ["Bank", "Copper"])
    assert strategy.choose_treasure(state, me, [bank, copper]) is copper
    me.buys, me.coins = 4, 39
    assert strategy.choose_gain(state, me, [colony, village]) is village
    me.coins += 1
    assert strategy.choose_gain(state, me, [colony, village]) is colony

    board.card_cost_reduction = 0
    for _, _, player in compiled_engines(board):
        assert [name for name, _ in player.balanced_gain_targets] == [
            "Workers' Village"
        ]


def test_roles_work_on_new_combinations_in_either_supply_order():
    cards = ["Village", "Smithy", "Workshop", "Throne Room", "Bank"]

    def generate(names):
        return [s for _, _, s in compiled_engines(BoardConfig(names))]

    plans = generate(cards)
    assert [genome_signature(s) for s in plans] == [
        genome_signature(s) for s in generate(cards[::-1])
    ]
    assert plans[0].balanced_gain_source == "Workshop"
    assert plans[0].balanced_gain_targets == [("Smithy", 5), ("Village", 5)]
    assert plans[0].protected_multipliers == ["Throne Room"]
    assert not list(compiled_engines(BoardConfig(["Smithy", "Bank"])))


def test_draw_purchases_depend_on_actions_already_owned():
    board = BoardConfig(["Village", "Smithy", "Militia"])
    family, _, strategy = next(compiled_engines(board))
    assert family == "Balanced actions"
    state, me = make_state(strategy)
    draw, village = map(get_card, ["Smithy", "Village"])
    for target in (draw, village, draw, village):
        assert strategy.choose_gain(state, me, [village, draw]) is target
        me.deck.append(get_card(target.name))


def test_discount_engine_checks_actual_cost_and_buys_then_commits():
    board = BoardConfig(["Bridge", "Village", "Smithy"])
    family, _, strategy = next(compiled_engines(board))
    assert family == "Stack discounts"
    state, me = make_state(strategy, board.kingdom_cards + ["Province"])
    province, smithy = map(get_card, ["Province", "Smithy"])
    choices = [province, smithy]
    me.coins, me.buys = 12, 2
    assert strategy.choose_gain(state, me, choices) is smithy
    me.cost_reduction = 2
    assert strategy.choose_gain(state, me, choices) is province
    me.coins, me.buys = 6, 1
    assert strategy.choose_gain(state, me, choices) is smithy
    me.deck.append(province)
    assert strategy.choose_gain(state, me, choices) is province
    me.deck.pop()
    state.supply["Province"] = 4
    assert strategy.choose_gain(state, me, choices) is province


def test_chained_attacks_use_squire_for_actions_or_trash_it_for_the_target():
    board = load_board("boards/old_witch_rabble.txt")
    strategy = next(
        s
        for _, focus, s in compiled_engines(board)
        if focus == "Rabble" and s.action_priority[0].card == "Recruiter"
    )
    state, me = make_state(strategy, board.kingdom_cards + ["Silver"])
    squire, recruiter, witch = map(get_card, ["Squire", "Recruiter", "Old Witch"])
    me.hand = [witch]
    actions = me.actions
    squire.play_effect(state)
    assert me.actions == actions + 2
    me.hand = []
    me.buys, me.coins = 1, 6
    squire.play_effect(state)
    assert me.buys == 3
    me.hand = [squire, recruiter]
    assert strategy.choose_action(state, me, me.hand) is recruiter
    assert strategy.choose_trash(state, me, [get_card("Estate"), squire]) is squire
    squire.on_trash(state, me)
    assert me.count_in_deck("Rabble") == 1

    state, me = make_state(names=["Silver", "Old Witch"])
    me.hand = [witch]
    squire.play_effect(state)
    assert me.count_in_deck("Silver") == 1


@pytest.mark.parametrize(
    "board_name",
    ["oslo", "old_witch_rabble", "groundskeeper_margrave", "stables_highway"],
)
def test_export_preserves_generated_decisions(board_name, tmp_path):
    board = load_board(f"boards/{board_name}.txt")
    plans = list(compiled_engines(board))
    assert plans
    for i, (_, _, player) in enumerate(plans):
        restored = save_strategy_as_python(
            player,
            tmp_path / f"engine{i}.py",
            board_config=board,
            clean_for_publication=False,
        )
        assert genome_signature(restored) == genome_signature(player)


def test_recommendation_explains_decisions_outside_the_priority_tables():
    board = load_board("boards/oslo.txt")
    strategy = next(
        s for _, _, s in compiled_engines(board) if "4 Colonies" in s.description
    )
    page = render_search_page(
        strategy,
        board,
        dict(
            validation=dict(
                win_share=0.7, interval=[0.65, 0.75], games=400, status="improved"
            ),
            board="oslo.txt",
            promoted=True,
            search_games=3000,
            incumbent_name="Big Money",
        ),
    )
    assert "Use Anvil to work toward 8 Magnate, 8 Workers&#x27; Village" in page
    assert "Play King&#x27;s Court first" in page
    assert "enough money and Buys for 4 copies of Colony" in page
