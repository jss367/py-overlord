import random
from pathlib import Path

from dominion.analysis.card_knowledge import (
    CARD_KNOWLEDGE,
    GUIDE_LESSONS,
    knowledge_candidates,
)
from dominion.analysis.challengers import distinct, money_control, opening_candidates
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import (
    CURATED_STRATEGY_GUIDES,
    render_strategy_index,
)
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from tests.test_shared_card_tactics import make_state


def test_search_compares_alternatives_and_preserves_export(tmp_path):
    originals = {"City Quarter", "Chapel", "King's Court", "Peddler"}
    board = BoardConfig(sorted(originals) + ["Village", "Smithy"])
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
    assert {c.focal for c in ideas} == originals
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


def test_all_guides_reviewed():
    from dominion.reporting.card_knowledge_review import BACKGROUND_GUIDES

    linked = {idea.guide for idea in CARD_KNOWLEDGE if idea.guide}
    other = [name for group in BACKGROUND_GUIDES.values() for name in group]
    assert len(other) == len(set(other))
    assert linked.isdisjoint(other)
    assert linked.union(other) == {g.filename for g in CURATED_STRATEGY_GUIDES}


def test_every_lesson_reaches_screen_and_exports(tmp_path):
    from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS

    remaining = {idea.proposal for idea in GUIDE_LESSONS}
    for path in sorted(Path("boards").rglob("*.txt")):
        board = load_board(path)
        if not any(
            idea.proposal in remaining
            and idea.card in board.kingdom_cards
            and list(idea.build(board))
            for idea in GUIDE_LESSONS
        ):
            continue
        money = money_control(board)
        screen = list(
            distinct(opening_candidates(board, money, random.Random(2)), money)
        )
        assert len(screen) <= 90, path
        for candidate in screen:
            for proposal in remaining.copy():
                if not candidate.label.startswith(proposal):
                    continue
                remaining.remove(proposal)
                player = candidate.player
                rules = (
                    player.gain_priority
                    + player.action_priority
                    + (player.free_gain_priority or [])
                )
                assert not SECOND_EDITION_REMOVED_CARDS.intersection(
                    r.card for r in rules
                )
                restored = save_strategy_as_python(
                    player,
                    tmp_path / f"policy{len(remaining)}.py",
                    "Policy",
                    clean_for_publication=False,
                )
                assert genome_signature(restored) == genome_signature(player)
    assert not remaining


def test_guide_rules_require_their_piles_and_setup():
    for card, name in [
        ("River Shrine", "riverboat_panic"),
        ("Tea House", "tea_house_kind_emperor"),
        ("Magnate", "oslo"),
        ("Anvil", "bilbao"),
    ]:
        idea = next(i for i in GUIDE_LESSONS if i.card == card)
        board = load_board(f"boards/{name}.txt")
        assert list(idea.build(board))
        assert not list(idea.build(BoardConfig(board.kingdom_cards)))
    baron = next(i for i in GUIDE_LESSONS if i.card == "Baron")
    assert not list(baron.build(BoardConfig(["Baron", "Laboratory"])))
    player = next(baron.build(BoardConfig(["Baron", "Crossroads", "Laboratory"])))
    assert [r.card for r in player.action_priority] == [
        "Laboratory",
        "Crossroads",
        "Baron",
    ]
    assert [r.card for r in player.gain_priority][-2:] == ["Silver", "Crossroads"]


def test_artisan_gain_switch_is_separate_from_buys():
    from dominion.ai.gain_context import FreeGainContext

    cards = ["Artisan", "Laboratory", "Sentry", "Butcher"]
    player = next(i for i in GUIDE_LESSONS if i.card == "Butcher")
    policy = next(player.build(BoardConfig(cards)))
    state, me = make_state(policy, names=cards + ["Province"])
    me.deck += [get_card("Sentry"), get_card("Sentry")]
    assert "Butcher" not in [r.card for r in policy.gain_priority]

    def gain():
        context = FreeGainContext.build(state, me, "Artisan", destination="hand")
        options = [
            get_card(c)
            for c in ("Butcher", "Laboratory", "Silver")
            if state.supply.get(c, 1)
        ]
        return policy.choose_free_gain(state, me, options, context).name

    assert gain() == "Laboratory"
    state.supply["Laboratory"] = 0
    assert gain() == "Butcher"
    state.supply["Province"] = 1
    assert gain() == "Silver"
