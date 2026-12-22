"""Check review coverage and the controls used to isolate search decisions."""

from pathlib import Path

from scripts.audit_strategy_limits import hook_index, scan
from scripts.probe_strategy_limits import observations


def test_separates_the_purchase_path_from_a_gain_and_finds_indirect_lookups():
    hooks = hook_index()
    source = """
class Example:
    def _choose_safe_buy(self):
        return player.ai.choose_buy(state, cards)
    def play_effect(self):
        player.ai.choose_buy(state, cards)
        getattr(player.ai, 'choose_private_option', None)
        return max(cards, key=value)
"""
    rows = scan(Path("dominion/cards/example.py"), source, hooks)
    assert [(r.kind, r.scope) for r in rows] == [
        ("adapter with strategy reference", "Example._choose_safe_buy"),
        ("purchase hook outside buying", "Example.play_effect"),
        ("other hook", "Example.play_effect"),
        ("effect selection", "Example.play_effect"),
    ]
    assert rows[1].implementation.startswith("dominion/ai/genetic_ai.py:")


def test_separates_strategy_rules_and_resource_comparisons():
    rows = scan(
        Path("generated_strategies/player.py"),
        "if cash >= 8:\n    rule = Rule.max_in_deck('Village', 2)",
        {},
    )
    assert [r.kind for r in rows] == ["resource comparison", "strategy rule"]


def test_probe_controls_reach_the_alternative_turns():
    # Verify the controls only. Improving what the AI does on its own
    # should change the observations without breaking this test.
    results = observations()
    assert results["Two purchases without veto"] == {
        "bought": ["Province", "Duchy"],
        "scores": [9, 7],
    }
    assert results["Last Province with exchange"] == {
        "gained": ["Province", "Duchy"],
        "vp": 9,
    }
    assert results["Copper to Candlestick Maker with exchange"] == {
        "gained": ["Candlestick Maker"],
        "coffers": 0,
    }
    assert results["Masterpiece without overpay"] == ["Masterpiece", "Province"]
    assert results["Wild Hunt with mode override"]["vp"] == 7
    assert results["King's Court"] == {"requests": ["pass"], "cards_drawn": 0}
    assert results["Workshop when buys prefer Smithy and free gains prefer Silver"] == [
        "Silver"
    ]
