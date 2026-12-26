"""Retest the seed 502 tie separately, without changing the selected strategy."""

import json
from pathlib import Path

from dominion.analysis.adaptive_refinement import _support_variants
from dominion.analysis.challenge_matches import play_matches, verdict
from dominion.analysis.challengers import _money
from dominion.boards.loader import load_board
from dominion.search import run_seed_base
from dominion.simulation.strategy_battle import StrategyBattle


if __name__ == "__main__":
    board = load_board("boards/baron_crossroads.txt")
    parent = _money(board, "Baron", 2, False, support="Laboratory")
    child = next(
        c
        for c in _support_variants(board, parent, spare=True)
        if c.player.gain_priority[-1].card == "Crossroads"
    )
    seed = run_seed_base(502) + 7_950_000
    with StrategyBattle(board_config=board, workers=6, log_frequency=0) as battle:
        (match,) = play_matches(
            battle, [(child.player, parent.player)], first_seed=seed, pairs=1000
        )
    if match.capped:
        raise RuntimeError("Incomplete comparison")
    result = dict(
        parent=parent.label, child=child.label, first_seed=seed, **verdict(match)
    )
    print(result)
    Path("scripts/data/crossroads_tie.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
