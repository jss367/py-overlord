"""The rules are fixed examples. The checked-in report records unresolved differences."""

import json
import random
import sys

import pytest

from dominion.cards.registry import CARD_TYPES
from scripts import audit_card_rules as audit

# Freeze the selection from the decision inventory at 51af2047. Later tactical
# reviews must not silently drop cards from these rules checks.
PREVIOUSLY_REVIEWED = {
    "Anvil",
    "Archive",
    "Armory",
    "Artificer",
    "Artisan",
    "Band of Misfits",
    "Barge",
    "Berserker",
    "Blockade",
    "Bounty Hunter",
    "Buried Treasure",
    "Butcher",
    "Captain",
    "Cargo Ship",
    "Chapel",
    "Church",
    "Clerk",
    "Colony",
    "Counterfeit",
    "Courier",
    "Courtier",
    "Dame Anna",
    "Dame Josephine",
    "Dame Molly",
    "Dame Natalie",
    "Dame Sylvia",
    "Den of Sin",
    "Emporium",
    "Engineer",
    "Forge",
    "Gear",
    "Ghost Town",
    "Groom",
    "Guardian",
    "Haven",
    "Inn",
    "Investment",
    "Ironworks",
    "Junk Dealer",
    "Knights",
    "Minion",
    "Moneylender",
    "Night Watchman",
    "Nomad Camp",
    "Overlord",
    "Patrician",
    "Patrol",
    "Platinum",
    "Quartermaster",
    "Remodel",
    "Rogue",
    "Scheme",
    "Sir Bailey",
    "Sir Destry",
    "Sir Martin",
    "Sir Michael",
    "Sir Vander",
    "Sleigh",
    "Spice Merchant",
    "Stables",
    "Taskmaster",
    "Torturer",
    "Trader",
    "Trail",
    "Watchtower",
    "Workshop",
}

CASES = {row["card"]: row for row in audit.examples()}
REPORT = audit.OUTPUT.read_text()


def test_scope_matches_remaining_registry():
    assert len(CASES) == 544
    assert CASES.keys() == CARD_TYPES.keys() - PREVIOUSLY_REVIEWED


@pytest.fixture(scope="module")
def findings():
    return {name: audit.differences(row) for name, row in CASES.items()}


@pytest.mark.parametrize("name", CASES)
def test_card_rules_against_reviewed_results(name, findings):
    row = CASES[name]
    assert len(row["cost"]) == 3 and all(
        isinstance(v, int) and v >= 0 for v in row["cost"]
    )
    assert row["types"] and row["types"] == sorted(set(row["types"]))
    assert row["scenario"] in {"play", "score", "play+score", "setup", "reaction"}
    assert "points" in row["expected"] or "score" not in row["scenario"]
    diff = findings[name]
    if diff:
        # A second discrepancy on a known card must also break the check.
        prefix = f"| [{name}]("
        line = next(
            (line for line in REPORT.splitlines() if line.startswith(prefix)), ""
        )
        assert f" | {audit.describe(diff)} | " in line, (name, diff)


def test_regenerating_report_cannot_silently_reopen_fixed_cases(findings):
    unresolved = {"Abundance", "Cage", "Charm", "Cutthroat", "Prince", "Search"}
    assert {name for name, diff in findings.items() if diff} <= unresolved
    assert all("cost" not in diff and "types" not in diff for diff in findings.values())


def test_report_tracks_fixes_and_each_unresolved_behavior_has_a_note(findings):
    assert audit.render(list(CASES.values()), findings) == REPORT
    notes = json.loads((audit.DATA / "notes.json").read_text())
    references = json.loads((audit.DATA / "references.json").read_text())
    for name, diff in findings.items():
        if diff:
            assert references.get(name, "").startswith("https://"), name
        if audit.categories(diff)["effect"]:
            assert notes.get(name), name


@pytest.mark.parametrize("name", ["Smithy", "Charm"])
def test_unexpected_effect_is_visible_even_on_an_already_flagged_card(
    name, monkeypatch
):
    original = CARD_TYPES[name].on_play

    def extra_buy(card, state):
        original(card, state)
        state.current_player.buys += 1

    baseline = audit.differences(CASES[name])
    monkeypatch.setattr(CARD_TYPES[name], "on_play", extra_buy)
    buys = CASES[name]["expected"].get("buys", 0)
    assert audit.differences(CASES[name]) == {**baseline, "buys": [buys, buys + 1]}


def test_audit_leaves_random_state_alone():
    before = random.getstate()
    audit.observe(CASES["Jewelled Egg"])
    assert random.getstate() == before


def test_strict_mode_rejects_difference_even_after_report_refresh(
    tmp_path, monkeypatch
):
    row = dict(CASES["Smithy"], expected={"hand": 99})
    monkeypatch.setattr(audit, "examples", lambda: [row])
    monkeypatch.setattr(audit, "OUTPUT", tmp_path / "report.md")
    monkeypatch.setattr(sys, "argv", ["audit", "--write-report"])
    audit.main()
    assert "hand 99 → 3" in audit.OUTPUT.read_text()
    monkeypatch.setattr(sys, "argv", ["audit", "--check"])
    audit.main()
    monkeypatch.setattr(sys, "argv", ["audit"])
    with pytest.raises(SystemExit) as exc:
        audit.main()
    assert exc.value.code == 1


def test_leaderboard_overlap_counts_entries_once_and_only_uses_card_names():
    results = {
        "Horse strategy": {"cards": ["Smithy"]},
        "Mixed": {"cards": ["Horse", "Hireling", "Hireling"]},
        "Price only": {"cards": ["Horse"]},
    }
    findings = {
        "Horse": {"cost": [[3, 0, 0], [0, 0, 0]]},
        "Hireling": {"hand": [0, 1]},
        "Smithy": {},
    }
    summary = audit.leaderboard_overlap(results, findings)
    assert summary["entries"] == 3
    assert summary["entries_with_flagged_cards"] == 2
    assert summary["entries_with_behavior_differences"] == 1
    assert summary["declared_card_matches"]["Mixed"] == {
        "behavior": ["Hireling"],
        "price_or_type_only": ["Horse"],
    }
