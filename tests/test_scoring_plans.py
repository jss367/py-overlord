"""Check blind scoring proposals, real card effects, and export of the selected plan."""

from random import Random

import pytest

from dominion.analysis.adaptive_refinement import refine_finalists
from dominion.analysis.challenge_matches import Match
from dominion.analysis.challengers import Candidate
from dominion.analysis.draw_plans import draw_plans
from dominion.analysis.scoring_plans import scoring_plans
from dominion.analysis.strategy_library import BASE_SUPPLY_CARDS, referenced_cards
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import render_search_page
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from tests.card_conservation import inventory
from tests.test_shared_card_tactics import make_state


def parent_for(board):
    focus, player = max(
        draw_plans(board, Random(1)), key=lambda pair: len(pair[1].action_priority)
    )
    return Candidate(player.name, player.description, player, focal=focus)


def cards(*names):
    return [get_card(name) for name in names]


def get_upgrade(board):
    return next(
        p for p in scoring_plans(board, parent_for(board)) if "contested" in p.label
    ).player


def test_discovers_both_routes_and_keeps_the_best_against_the_parent(tmp_path):
    board = load_board("boards/butcher_sentry.txt")
    parent = parent_for(board)
    before = genome_signature(parent.player)

    def stage(name, matches, pairs):
        assert all(other is parent for _, other in matches)
        if name == "Explore":
            assert any("buy two Provinces" in c.label for c, _ in matches)
            assert any("Buy one Butcher" in c.label for c, _ in matches)
            assert any("Gain one Butcher" in c.label for c, _ in matches)
        return [
            Match((0.7 if "contested" in c.label else 0.5,) * pairs, 0, 0, 0)
            for c, _ in matches
        ]

    winner, record = refine_finalists(board, [parent], [parent], stage, 8, Random(1))
    assert record["advanced"] == winner.label
    assert genome_signature(parent.player) == before
    assert not any("Add up to 1 Butcher" in label for label in record["descendants"])
    saved = save_strategy_as_python(
        winner.player, tmp_path / "best.py", clean_for_publication=False
    )
    assert genome_signature(saved) == genome_signature(winner.player)
    assert referenced_cards(saved) - BASE_SUPPLY_CARDS == {
        "Laboratory",
        "Artisan",
        "Sentry",
        "Throne Room",
        "Candlestick Maker",
        "Butcher",
    }
    state, me = make_state(saved, [*board.kingdom_cards, "Province", "Duchy"])
    state.supply.update(Province=5, Laboratory=0)
    me.hand = cards("Estate", "Artisan", "Gold", "Gold", "Silver")
    me.actions = me.buys = 1
    before = inventory(state)
    get_card("Artisan").play_effect(state)
    assert me.gained_cards_this_turn == ["Butcher"]
    # Sentry continues to thin normally. Its trash priorities must not be
    # shared with the action that spends Coffers for a Province.
    estate = get_card("Estate")
    assert me.ai.choose_sentry_disposition(state, me, estate, [estate]) == "trash"
    state.phase = "action"
    state.handle_action_phase()
    state.handle_treasure_phase()
    state.handle_buy_phase()
    assert [c.name for c in state.trash] == ["Artisan"]
    assert me.gained_cards_this_turn == ["Butcher", "Province", "Province"]
    assert me.bought_this_turn == ["Province"]
    assert inventory(state) == before
    page = render_search_page(
        saved,
        board,
        dict(
            validation=dict(
                win_share=0.6, interval=[0.55, 0.65], games=400, status="improved"
            ),
            board="kingdom.txt",
            promoted=True,
            search_games=6000,
            incumbent_name="Big Money",
        ),
    )
    assert "With Butcher" in page and "Some copies missing" in page


@pytest.mark.parametrize(
    "left,owned,provinces,have,expected",
    [
        (1, 4, 4, False, False),
        (0, 10, 4, False, False),
        (0, 4, 4, False, True),
        (0, 4, 4, True, False),
        (0, 4, 1, False, False),
    ],
)
def test_timing_uses_public_piles_and_own_cards(left, owned, provinces, have, expected):
    board = BoardConfig(["Hunting Party", "Artisan", "Butcher"])
    player = get_upgrade(board)
    state, me = make_state(player, [*board.kingdom_cards, "Province", "Duchy"])
    state.supply.update(Province=provinces, **{"Hunting Party": left})
    me.deck = cards(*(["Hunting Party"] * owned))
    if have:
        me.deck.append(get_card("Butcher"))
    assert me.ai.choose_buy(state, cards("Butcher", "Silver")).name == "Silver"
    get_card("Artisan").play_effect(state)
    assert ("Butcher" in me.gained_cards_this_turn) == expected


@pytest.mark.parametrize(
    "hand,saved,buys,expected",
    [
        (["Gold", "Gold", "Gold"], 0, 1, None),
        (["Gold", "Gold", "Gold", "Silver"], 0, 1, "Gold"),
        (["Artisan", "Gold", "Gold"], 0, 1, None),
        (["Artisan", "Gold", "Gold", "Silver"], 0, 1, "Artisan"),
        (["Sentry", "Copper"], 0, 1, None),
        (["Sentry", "Copper"], 1, 1, "Sentry"),
        (["Artisan", *(["Gold"] * 5)], 0, 2, None),  # Protect both purchases at $17.
        (["Artisan", *(["Gold"] * 5)], 0, 1, "Artisan"),
        (["Province"], 2, 1, None),
    ],
)
def test_upgrade_uses_current_hand_coffers_and_buys(hand, saved, buys, expected):
    board = load_board("boards/butcher_sentry.txt")
    state, me = make_state(get_upgrade(board), ["Province", "Duchy"])
    me.hand = cards(*hand)
    me.coin_tokens = saved
    me.buys = buys
    get_card("Butcher").play_effect(state)
    assert [c.name for c in state.trash] == ([expected] if expected else [])
    assert me.gained_cards_this_turn == (["Province"] if expected else [])


def test_substitute_upgrader_uses_legal_remodel_options_without_spending_coffers():
    board = BoardConfig(["Hunting Party", "Artisan", "Remodel", "Market"])
    plan = get_upgrade(board)
    assert "Butcher" not in referenced_cards(plan)
    state, me = make_state(plan, ["Province", "Duchy", "Copper"])
    me.hand = cards("Estate", "Gold", "Artisan", "Gold", "Silver")
    me.coin_tokens = 1
    get_card("Remodel").play_effect(state)
    assert [card.name for card in state.trash] == ["Artisan"]
    assert me.gained_cards_this_turn == ["Province"] and me.coin_tokens == 1


def test_purchase_route_uses_live_costs_and_coffers_before_normal_scoring(tmp_path):
    board = BoardConfig(["Laboratory", "Market"])
    (buy,) = scoring_plans(board, parent_for(board))
    saved = save_strategy_as_python(
        buy.player, tmp_path / "buy.py", clean_for_publication=False
    )
    state, me = make_state(saved, ["Province", "Laboratory", "Gold"])
    me.coins, me.coin_tokens, me.buys = 13, 1, 2
    choices = cards("Province", "Laboratory", "Gold")
    assert me.ai.choose_buy(state, choices).name != "Province"
    me.cost_reduction = 1
    assert me.ai.choose_buy(state, choices).name == "Province"
    state.phase = "buy"
    state.handle_buy_phase()
    assert me.bought_this_turn == ["Province", "Province"]


def test_unreachable_gains_and_missing_buys_do_not_invent_routes():
    board = BoardConfig(["Laboratory", "Butcher", "Throne Room", "Workshop"])
    plans = list(scoring_plans(board, parent_for(board)))
    assert plans and all("Buy one Butcher" in p.label for p in plans)
    plain = BoardConfig(["Laboratory", "Sentry"])
    assert not list(scoring_plans(plain, parent_for(plain)))


def test_blind_search_offers_both_finishes_before_unsealing_opponents(
    tmp_path, monkeypatch
):
    from dominion import search
    from dominion.simulation import strategy_battle

    def forbid(*args, **kwargs):
        pytest.fail("Blind selection must not load a saved strategy")

    def simulate(battle, matchups, *, first_seed, pairs):
        # Send draw with a gainer to refinement without naming any cards,
        # then favor upgrades to check that selection and export retain them.
        def score(player):
            if (player.card_decision_policies or {}).get("butcher"):
                return 2
            return int(
                player.name == "Chained draw" and bool(player.free_gain_priority)
            )

        return [
            Match((0.5 + 0.2 * (score(a) - score(b)),) * pairs, 0, 0, 0)
            for a, b in matchups
        ]

    monkeypatch.setattr(search, "library_players", forbid)
    monkeypatch.setattr(strategy_battle, "StrategyLoader", forbid)
    monkeypatch.setattr(search, "play_matches", simulate)
    board = "boards/butcher_sentry.txt"
    config = dict(blind=True, seed=701, search_games=6000, validation_pairs=100)
    old = search.run(board, tmp_path / "old", scoring=False, **config)
    new = search.run(board, tmp_path / "new", **config)
    assert new["stages"][:3] == old["stages"][:3]
    assert new["search_games"] == old["search_games"] == 6000
    assert new["scoring"] and not old["scoring"]
    assert all(
        "Upgrade for extra Provinces" not in row["left"]
        for stage in old["stages"]
        for row in stage["matches"]
    )
    trials = next(stage for stage in new["stages"] if stage["stage"] == "Explore")
    assert any("buy two Provinces" in row["left"] for row in trials["matches"])
    assert new["promoted"] and "Upgrade for extra Provinces" in new["challenger"]
