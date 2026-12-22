# Simulator rules audit and experiment replay

## Scope and official sources

The first pass covers the seven cards shared by the two highest entries in the saved September 17 standings, plus Emporium from the Patrician pile. The rankings only set the audit order. The [decision inventory](card-tactical-inventory.md) records the scope of each review. Fifteen of the 138 saved strategies list at least one of Patrol, Patrician, Emporium or Taskmaster. That shows possible exposure. A strategy can leave those cards unplayed, and its opponent can introduce another pile.

| Source | Checks and corrections |
| --- | --- |
| [Intrigue, second edition, pages 5–6](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Intrigue-2nd-Edition.pdf#page=5) | Patrol draws three without granting an Action. The next four cards are revealed, Victory cards and Curses move to hand and the rest are ordered. Torturer draws three and offers each opponent a discard or a Curse into hand. |
| [Empires, pages 5, 8 and 9](https://www.riograndegames.com/wp-content/uploads/2016/01/Dominion_Empire_rule.pdf#page=8) | Five cards per half of the split pile. Patrician shuffles if needed and checks the current coin price. Emporium gives a card, an Action and a coin. It grants two VP tokens on gain with five or more Actions in play. It has no intrinsic VP. |
| [Plunder, page 7](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=7) | Taskmaster depends on a subsequent gain costing exactly five coins at gain time. Check each play separately, release unqualified plays at cleanup and preserve qualified ones through opponents' turns. |
| [Hinterlands, second edition, page 5](https://www.riograndegames.com/wp-content/uploads/2022/05/Hinterlands2nd.pdf#page=5) | Inn's discard and optional selection of physical Actions on gain, including the Inn. The default player still selects every Action. |
| [Prosperity, page 2](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Prosperity.pdf#page=2) | Colony points and depletion, Platinum income, prices and two- to four-player pile counts. |
| [Dominion, second edition, page 12](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf#page=12) and [Cornucopia & Guilds, page 4](https://www.riograndegames.com/wp-content/uploads/2024/02/CornucopiaGuilds.pdf#page=4) | Artisan gains at the current price to hand before topdecking. Butcher pays Coffers for one replacement. |

The control player had a separate defect. Big Money Smithy version 3 treated an integer Province count as an object, so it saw zero Provinces even at the start. Multiple factories also shared a display name. The display name and its aliases now select the same factory. Use a historical checkout to reproduce results that depended on older alias resolution.

## Reproduce the controlled audit

[Saved games](../scripts/data/replays/leaderboard.json) contain five deliberately selected matchups with 100 seeds per matchup, each played once per seat. The first seed for matchup number i, starting at zero, is 79000000 + 10000 × i. The board is the ordered union of the two players' referenced piles. Use the saved boards even if the players' preferences change. Each game starts with fresh players. Scores and winner indices are in starting-seat order. The seat field locates the first named player.

- The original games use revision dd7ec9a59af890f6caa6dca3e9e598c375f7a910.
- The intermediate games include the card corrections with the original Big Money Smithy player. To reproduce that control, use the original revision of `dominion/strategy/strategies/big_money_smithy2.py` with the current card logic and the display name in the fixture.
- The expected games include the corrected control player. Of 1,000 games, 410 switched winners. The card corrections changed 253 winners and the control correction changed another 157. All games finished within the turn limit. The figures measure five specific matchups. They cannot estimate the fraction of erroneous games in the historical tournament.

Run the same checks as CI from the repository root.

```sh
PYTHONHASHSEED=0 python -m dominion.replay --fixtures
python -m pytest -q tests/test_leaderboard_rules.py tests/test_experiment_replay.py tests/test_card_conservation.py tests/test_butcher.py
```

CI reads only plain JSON and resolves registered players. It checks every score, turn count, ending and winning seat. Inspect a divergence against the printed rules. If a correction changes legitimate outcomes, preserve the prior evidence and update the expected games in review. The runner never rewrites these files or replaces the standings.

## Local experiments

Normal battles, tournament pairings, searches and genetic evaluations record both players in actual seat order, setup, available piles, inputs, Python version, random seed or generator state, scores, turns and game ending. The standard battle workers share one SQLite archive. Independent two-player research loops using strategy adapters and GameState.play_turn record per process. A search writes the machine-local archive name to replay.txt beside the selection record.

The local archive lives under `~/.local/state/py-overlord/experiments/`. Files contain executable Python policy snapshots, including closures. Keep this directory private. Never import someone else's database into it. Shared regression cases should use the portable JSON format. Set `PY_OVERLORD_RECORD=0` before launching an exploratory run to disable recording. Local evidence grows with the number of games and distinct policies.

```sh
python -m dominion.replay
python -m dominion.replay --card Patrol
python -m dominion.replay --run "$(cat reports/search/butcher_sentry/seed-61/replay.txt)" --all
```

The first command finds changed card implementations by file content. It includes split pile partners and setup cards. Shared engine changes conservatively select all boards. The existing catalog pre-commit hook runs this comparison against staged code when card, game, AI or strategy files change. Install that hook with `python scripts/install_catalog_hook.py` if needed. Large archives can take a long time. Set `PY_OVERLORD_REPLAY=0` to defer the local hook and run the first command separately. An unreadable archive is reported and left pending while other archives are checked. Completed checks are cached per game and input fingerprint. The second command narrows pending checks to one card. The third forces a full replay of one local search. The games and rechecks tables retain original and subsequent outcomes separately. A change in a winner is reported separately from changes in scores or turns.

Basic battle checks validate resources and pile counts after every phase and independently grade the final scores. Direct gain checks enforce menu membership, price and per-play limits for the supported gainers. Use `PY_OVERLORD_CHECKS=closed` for strict phase-by-phase physical inventory checks on ordinary Supply boards. Global decks and special mats outside the physical inventory require separate tests. The CI fixtures use closed checks.

Replays evaluate the saved decisions under current engine and imported strategy code. They do not repeat candidate selection, recover missing historical games, reproduce arbitrary manual game-state surgery or certify an untested interaction. A changed comparison calls for reevaluating the affected recommendation. The archived leaderboard lacks individual seeds, so refreshing it requires a new tournament.
