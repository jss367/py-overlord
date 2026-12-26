import random

from dominion.analysis.card_knowledge import CARD_KNOWLEDGE, knowledge_candidates
from dominion.analysis.challengers import distinct, money_control, opening_candidates
from dominion.boards.loader import BoardConfig
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import (
    CURATED_STRATEGY_GUIDES,
    render_strategy_index,
)
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from tests.test_shared_card_tactics import make_state


def test_search_compares_alternatives_and_preserves_export(tmp_path):
    board = BoardConfig([idea.card for idea in CARD_KNOWLEDGE] + ["Village", "Smithy"])
    money = money_control(board)

    def screen(classic):
        return list(
            distinct(
                opening_candidates(board, money, random.Random(1), classic=classic),
                money,
            )
        )

    candidates = screen(False)
    ideas = [c for c in candidates if c.family == "Card knowledge"]
    assert {c.focal for c in ideas} == {idea.card for idea in CARD_KNOWLEDGE}
    assert not any(c.family == "Card knowledge" for c in screen(True))
    baseline = opening_candidates(board, money, random.Random(1), card_knowledge=False)
    assert [c.label for c in distinct(baseline, money)] == [
        c.label for c in candidates if c.family != "Card knowledge"
    ]
    assert not list(knowledge_candidates(BoardConfig(["Village", "Smithy"])))
    for i, c in enumerate(ideas):
        assert any(
            other.focal == c.focal and other.family == "money" for other in candidates
        )
        restored = save_strategy_as_python(
            c.player,
            tmp_path / f"idea{i}.py",
            "Hypothesis",
            clean_for_publication=False,
        )
        assert genome_signature(restored) == genome_signature(c.player)


def test_quarter_waits_for_two_other_actions_and_keeps_copy_limit():
    board = BoardConfig(["City Quarter", "Smithy"])
    player = list(knowledge_candidates(board))[-1][1]
    state, me = make_state(player)
    rule = next(r for r in player.gain_priority if r.card == "City Quarter")
    me.hand = [get_card("City Quarter"), get_card("Smithy")]
    assert not rule.condition(state, me)
    me.discard.append(get_card("Smithy"))
    assert rule.condition(state, me)
    me.deck.append(get_card("City Quarter"))
    assert not rule.condition(state, me)


def test_chapel_yields_to_smithy_when_there_is_nothing_to_trash():
    board = BoardConfig(["Chapel", "Smithy"])
    player = list(knowledge_candidates(board))[-1][1]
    state, me = make_state(player)
    state.supply["Province"] = 8
    chapel, smithy = get_card("Chapel"), get_card("Smithy")
    me.deck = [get_card("Copper") for _ in range(6)]
    me.hand = [chapel, smithy, get_card("Copper")]

    def choose():
        return player.choose_action(state, me, [chapel, smithy, None])

    assert choose() is smithy
    me.hand.append(get_card("Estate"))
    assert choose() is chapel
    state.supply["Province"] = 3
    assert choose() is smithy
    me.hand.append(get_card("Copper"))
    assert choose() is chapel


def test_multiplier_and_discount_require_live_support():
    for card, partner in [("King's Court", "Smithy"), ("Peddler", "Village")]:
        player = next(knowledge_candidates(BoardConfig([card, partner])))[1]
        state, me = make_state(player)
        rule = next(r for r in player.gain_priority if r.card == card)
        me.in_play = [get_card(partner)]
        assert not rule.condition(state, me)
        me.in_play.append(get_card(partner))
        if card == "Peddler":
            assert not rule.condition(state, me)
            me.in_play.append(get_card(partner))
        assert rule.condition(state, me)


def test_catalog_reflects_registry_and_links_only_published_evidence():
    page = render_strategy_index([], curated_guides=iter(CURATED_STRATEGY_GUIDES))
    for idea in CARD_KNOWLEDGE:
        assert idea.evidence in page
        assert idea.confidence in page
        if idea.guide:
            assert idea.guide in {g.filename for g in CURATED_STRATEGY_GUIDES}
            assert f'href="{idea.guide}"' not in render_strategy_index([])


def test_batches_reject_mixed_knowledge_versions(monkeypatch, tmp_path):
    import json
    import sys
    import pytest
    from dominion.analysis.card_knowledge import KNOWLEDGE_VERSION
    from scripts import search_random_kingdoms, study_card_purchases

    class StopAfterManifest(Exception):
        pass

    def capture(path, config):
        assert config["card_knowledge_version"] == KNOWLEDGE_VERSION
        config["card_knowledge_version"] -= 1
        path.write_text(json.dumps(config))
        raise StopAfterManifest

    for module, args in [
        (search_random_kingdoms, []),
        (study_card_purchases, ["targeted"]),
    ]:
        folder = tmp_path / module.__name__
        monkeypatch.setattr(sys, "argv", ["study", *args, str(folder)])
        monkeypatch.setattr(module, "write_json", capture)
        with pytest.raises(StopAfterManifest):
            module.main()
        with pytest.raises(SystemExit) as exc:
            module.main()
        assert exc.value.code == 2
