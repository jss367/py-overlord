from dominion.analysis.card_capabilities import capabilities_for
from dominion.analysis.deck_plans import compile_plan, interaction_plans
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.strategy.enhanced_strategy import PriorityRule
from scripts import study_card_purchases as study
from tests.test_shared_card_tactics import make_state


def test_purchase_restriction_keeps_card_gainable():
    state, player = make_state()
    player.ai.strategy.gain_priority = [PriorityRule("Smithy"), PriorityRule("Village")]
    player.ai.excluded_purchase = "Smithy"
    player.ai.purchase_audit = []
    player.coins, player.buys = 4, 1
    state.phase = "buy"
    state.handle_buy_phase()
    assert player.ai.purchase_audit == ["Village"]
    assert state.supply["Smithy"] == 10
    assert state.gain_from_supply(player, "Smithy")
    assert state.supply["Smithy"] == 9
    assert player.ai.purchase_audit == ["Village"]


def test_plans_for_each_target_and_new_roles():
    assert capabilities_for("Mastermind").is_multiplier
    assert capabilities_for("Haggler").is_gainer
    assert capabilities_for("City Quarter").draw >= 2
    for name in study.TARGETS:
        board = BoardConfig([name, "Smithy", "Village"])
        plans = list(interaction_plans(board))
        assert any(name in dict(p.build) for p in plans)
        if name == "Haggler":
            assert any(("Village", 3) in p.gains for p in plans)
        if name == "Chapel":
            assert {p.copper_floor for p in plans} == {3, 5, 7}
        if name == "Peddler":
            player = compile_plan(board, plans[0])
            rule = next(r for r in player.gain_priority if r.card_name == name)
            state, me = make_state(player)
            assert not rule.condition(state, me)
            me.in_play = [get_card("Village"), get_card("Smithy")]
            assert rule.condition(state, me)


def test_debt_sample_has_one_debt_card():
    coins = study.pool()
    debt = set(study.pool(include_debt=True)) - set(coins)
    assert {"Daimyo", "City Quarter"} <= debt
    for card in debt:
        sample = study.sample(coins, card, 42)
        assert len(set(sample)) == 10
        assert [n for n in sample if get_card(n).cost.debt] == [card]


def test_separate_final_shuffles(monkeypatch):
    calls = []

    def fake(battle, left, right, target, seed, pairs, **kwargs):
        calls.append((left, right, seed, pairs))
        return study.Match((0.5,) * pairs, 0, 0, 0), pairs

    monkeypatch.setattr(study, "match", fake)
    board = BoardConfig(["Chapel", "Village", "Smithy", "Witch", "Market"])
    with study.StrategyBattle(board_config=board, record=False) as battle:
        result = study.tournament(battle, "Chapel", 123)
    direct, omission = calls[-2:]
    assert direct[0] is omission[0] is omission[1]
    assert direct[1] is not direct[0]
    assert max(s + n for _, _, s, n in calls[:-2]) <= direct[2]
    assert direct[2] + direct[3] <= omission[2]
    assert result["direct"]["games"] == result["omission"]["games"] == 200


def test_report_counts_only_the_focal_card_and_links_failures(tmp_path):
    config = dict(mode="targeted", targets=["Chapel", "Highway"], boards=32)
    row = dict(
        seed=1,
        target="Chapel",
        cards=["Chapel", "Highway"],
        with_card="A < B",
        without="money",
        games=800,
        direct={"win_share": 0.6},
        omission={"win_share": 0.75},
        bought=198,
    )
    study.report(tmp_path, config, {1: row}, {2})
    html = (tmp_path / "index.html").read_text()
    assert html.count('href="1/summary.json"') == 1
    assert 'href="2/error.txt"' in html
    assert "198 / 200" in html and "A &lt; B" in html
    assert "1 of 64 boards" in html


def test_debt_report_uses_final_selection(tmp_path):
    config = dict(mode="debt", targets=["Daimyo"], boards=2)
    rows = {
        i: dict(
            seed=i, cards=["Daimyo"], targets=[] if i == 1 else ["Daimyo"], games=1200
        )
        for i in (1, 2)
    }
    study.report(tmp_path, config, rows, set())
    html = (tmp_path / "index.html").read_text()
    assert "1 / 2" in html and "2,400 games" in html
    assert 'href="1/index.html"' in html
