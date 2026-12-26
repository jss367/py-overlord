# Notes for agents working in this repo

## Publish written strategy guides as HTML

Follow the [strategy publishing instructions in AGENTS.md](AGENTS.md#publish-strategy-guides-as-html).
User-facing strategy recommendations and search findings must be HTML guides,
with sources in `dominion/reporting/curated_strategy_guides/`, registered in
`CURATED_STRATEGY_GUIDES`, and published in `reports/strategies/` by catalog
regeneration. Existing Markdown strategy writeups are legacy material, not the
format to use for new guides. Developer documentation may remain Markdown.

## There is no strategy registry to update

`StrategyLoader` (`dominion/strategy/strategy_loader.py`) is the single index of
strategies. It discovers every `create_*() -> EnhancedStrategy` factory in
`dominion/strategy/strategies/` and `generated_strategies/` at import time, and
everything downstream — `StrategyBattle`, `compare_all_strategies.py`, the HTML
catalog — reads from it.

To add a strategy, drop a module in one of those directories with a
`create_<name>() -> EnhancedStrategy` factory (the return annotation is required;
that is how the loader finds it). Do not add a lookup table anywhere else.

## Board selection

Follow the [current-edition board rule](AGENTS.md#use-current-edition-cards-on-new-boards).
Use retired cards only on explicit user request.

## Strategy search coverage

Search results are limited by the decisions the policy can express. When a
kingdom includes gainers, separate purchase priorities from free-gain priorities
and consider the destination and current hand. Include clean combinations of
synergistic cards before adding unrelated support. Vary interacting settings
together during refinement, and retain promising strategy families even when
they are outside the first screen's leaders. Select the recommendation before
evaluating it on fresh, seat-balanced validation games. Preserve reproduction
commands for earlier results when changing the search space.

## Keep the committed board and strategy catalog current

`PYTHONPATH=. python scripts/render_catalog.py` rebuilds
`reports/strategies/index.html`, `reports/boards/index.html`, and one page per
strategy and board. It runs in a couple of seconds.

The generated pages under `reports/strategies/`, `reports/boards/` and `reports/cards/`, plus
`reports/index.html`, are committed. Regenerate them whenever a strategy or board
changes. These catalog directories are renderer-owned; regeneration removes
obsolete HTML pages. Put custom reports elsewhere under `reports/`.

Catalog regeneration preserves tournament standings and their embedded result
data in `reports/strategies/leaderboard.html`. Do not restore the old leaderboard after rendering: that would
discard updated presentation and freshness notices. Simulation input changes
mark results as outdated; guide and presentation edits do not. Legacy standings
are migrated with unknown freshness, never silently treated as a new tournament.

Run `python scripts/install_catalog_hook.py` once to enable automatic updates.
The pre-commit hook builds from staged sources, updates changed reports, and
stops so you can review and stage them. It does not stage files or overwrite
unstaged report edits. Existing hooks are preserved. Shared Git hook directories
also cover other worktrees whose branches contain the hook script.

`python scripts/check_catalog.py` compares a clean regeneration seeded with saved
tournament results against every committed catalog page, including standings
and strategy coverage. CI runs the same check and rejects stale catalogs.

## Checks before opening a PR

```
pytest -q
python -m ruff check .
```

## Record reusable card findings

Follow the [card evidence workflow](AGENTS.md#carry-card-findings-into-future-searches)
for strategy investigations, including negative results and setup restrictions.
