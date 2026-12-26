"""Preserve historical experiments while keeping new kingdoms current."""

from pathlib import Path

from dominion.boards.loader import load_board
from dominion.cards.editions import SECOND_EDITION_REMOVED_CARDS
from dominion.cards.registry import get_card

# Existing calibration fixtures share these original Base cards.
BASE = {"Adventurer", "Chancellor", "Feast", "Thief", "Woodcutter"}
EXCEPTIONS = {
    "calibration/chapel_witch": BASE - {"Thief"},
    "calibration/courtyard_bm": BASE,
    "calibration/gardens_workshop": BASE - {"Adventurer"},
    "calibration/jack_bm": BASE,
    "calibration/mountebank_bm": BASE | {"Mountebank"},
    "calibration/rebuild_duchy": BASE,
    "calibration/smithy_bm": BASE,
    "calibration/wharf_bm": BASE,
    "calibration/witch_bm": BASE,
    "hunting_grounds_ghost_ship": {
        "Cache",
        "Farming Village",
        "Ghost Ship",
        "Woodcutter",
    },
    "jerusalem": {"Ambassador", "Goons", "Ill-Gotten Gains", "Sea Hag"},
    "random_unused_card_kingdom": {"Counting House", "Embassy"},
    "suzhou": {"Great Hall"},
}


def test_only_explicit_board_exceptions_use_retired_cards():
    root = Path("boards")
    actual = {}
    for path in root.rglob("*.txt"):
        board = load_board(path)
        cards = {get_card(name).name for name in board.kingdom_cards}
        if board.riverboat:
            cards.add(get_card(board.riverboat).name)
        if retired := cards & SECOND_EDITION_REMOVED_CARDS:
            actual[path.relative_to(root).with_suffix("").as_posix()] = retired
    assert actual == EXCEPTIONS
