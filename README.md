<img src="assets/crowned-owl.svg" width="96" alt="PyOverlord crowned owl">

# py-overlord

[Browse the strategy guides, boards, and rankings](https://jss367.github.io/py-overlord/).

Requires Python 3.14 or newer.

## Find a stronger player for a board

Give the search a text file with one kingdom card per line. The same
[board format](dominion/boards/loader.py) supports landscapes and traits.

```bash
python -m dominion.search --board boards/old_witch_rabble.txt --workers 8 --seed 61 --pairs 10 --validation-pairs 1000
```

The installed command is `dominion-search`. By default, a short tournament
between Big Money Late Points and up to five compatible library players
chooses the player to beat. A library player must beat Big Money in that
screen to qualify. Use `--incumbent "Suzhou Groundskeeper Engine"`
on `boards/suzhou.txt` to target a specific registered strategy.

The search tries individual cards, combinations, engines, free-gain priorities
and variations on the existing player's settings. It saves one challenger
before playing fresh games in both seats. It adopts that player when the
95% interval clears 50% with at least 100 pairs, subject to a second check
for a clear drop against Big Money. A capped validation game blocks adoption.
Search, validation and the second check use separate shuffles. Reusing a
seed on the same board replays those shuffles.

By default the example writes to `reports/search/old_witch_rabble/seed-61/`.
Choose `--output-dir` to keep separate runs with the same board and seed.

- `index.html` explains the decision and shows the recommended player’s rules.
- `strategy.py` exposes `create_recommendation()` for the selected player,
  including the original when the evidence for switching is weak.
- `challenger.py` exposes `create_challenger()` for the exact policy tested.
- `selection.json` records the search before validation. `result.json` adds
  the match results, control comparison when applicable and final decision.

Read the [eight-board results and reproduction commands](reports/strategies/challenger-search-results.html)
for the winning policies, failed challenges and limits of the comparison.

### Discover a deck without loading registered opponents

`--blind` skips the strategy library. It uses Big Money Late Points as the
baseline and constructs deck plans from card roles and reusable hypotheses.
Some hypotheses come from guides to the boards in the benchmark. To run
without the card knowledge library, add `--no-card-knowledge`. A plan can specify
opening buys, target counts, free gains, play order and when to switch to
points. During refinement it also tries complete engines. These can balance
draw against available Actions, play Treasures in a deliberate order, chain
attacks and delay scoring for multiple discounted purchases. They compete
with the original plans and simpler money strategies for the same budget.

After the first two rounds the search keeps up to 14 contenders, reserving
room for different builds and free-gain orders. It plays them against two
leaders from the same search. Five decks advance to the finals.

Adaptive refinement keeps the leader and chooses up to two more finalists.
Decks with the same Kingdom purchases and planned free gains count once.
Within two percentage points of the best remaining score, prefer the deck
with the least overlap with its closest selected deck. Ties keep score order.
The eight trials split 3/3/2 across three decks or 5/3 across two. Unused
trials go to decks with more variations. Use `--two-parents` to replay the
earlier selection and allocation. See the [comparison on three boards](reports/strategies/baron-crossroads-guide.html#parent-selection).

With rival matches, `--novel-purchases` keeps the first two distinct approaches
and looks for a third finalist with new Kingdom purchases. It splits the eight
trials 4/2/2 if one qualifies. It retests only outright winners, as in the
[six-board comparison](reports/strategies/refinement-benchmark.html).

Each change plays head-to-head against its original deck. Up to two winners
get a retest. If a slot remains, the best complete result from 48% through
50% gets one rematch. Only an outright first-round winner can generate two
more variations. A deck must beat its original on fresh shuffles to join
the finals. All five original decks keep their seats. Use `--strict-retests`
to replay the previous rule. See the [near-tie experiment](reports/strategies/baron-crossroads-guide.html#near-ties).

For simple decks with Silver and an extra Buy, refinement can spend up to two
of those trials on Kingdom cards costing less than Silver. It puts them after
Silver so they can use leftover coins. Use `--no-spare-buys` to replay the
earlier search. See the [Baron and Crossroads comparison](reports/strategies/baron-crossroads-guide.html#spare-buys).

The finalists face Big Money and one another on new shuffles. Half of each
score comes from the average over all opponents and half from the average
against the two hardest. The results page shows the changes tried, their
parent decks and each final matchup. If the winner fails the independent
check against Big Money, the recommendation is Big Money.

Automatic searches also use this ranking when the library tournament
leaves Big Money as the baseline. A named challenge still prioritizes
performance against the requested opponent.

```bash
python -m dominion.search --board boards/suzhou.txt --blind --search-games 3000 --seed 501 --validation-pairs 200 --workers 8
```

The example saves the recommendation in `reports/search/suzhou/blind-seed-501/`.
`--search-games` sets an even selection budget for blind runs, overriding
`--pairs`. The example adds 400 validation games to that budget. Omit
`--blind` to use the new proposals against library players or a specific
incumbent. Use `--classic` to replay the earlier generator and ranking.

[See how the search found Sentry and Artisan](reports/strategies/discovering-draw-engines.html).
Draw that replaces its Action can now be combined with independent choices
of trashing, extra Actions, extra Buys and a gainer that can reach the draw
pile. The default search tests up to 16 combinations at two sizes. Use
`--no-chained-draw` to replay the preceding search. This comparison runs
both versions before loading a benchmark opponent.

```bash
PYTHONPATH=. python scripts/benchmark_blind_search.py --compare-draw --board butcher_sentry --seed 501 --games 6000 --validation-pairs 500 --test-pairs 500 --workers 8
```

### Test how a draw deck finishes

The default search tests extra purchases and Province upgrades when a draw
deck reaches adaptive refinement. It plays each variation against its parent
before the finals, using the existing game budget. Use `--no-scoring-plans`
to replay the earlier draw search. [The results and reproduction commands](reports/strategies/discovering-draw-engines.html#two-provinces)
include the independent matches against both hand-built players.

```bash
PYTHONPATH=. python scripts/benchmark_blind_search.py --compare-scoring --board butcher_sentry --seed 701 --games 6000 --validation-pairs 500 --test-pairs 500 --workers 8
```

### Compare adaptive and fixed refinement

With `--search-games`, the two adaptive rounds use up to 5% and 4% of the
budget, drawn from the finals. Skipped rounds cost nothing. With `--pairs`,
each new matchup uses that many seat pairs and adds to the total game count.
Use `--fixed-refinement` to replay the prior search.

```bash
PYTHONPATH=. python scripts/benchmark_blind_search.py --compare-refinement --seed 3101 --workers 8
```

The comparison checks that both searches produced identical opening,
refinement and rival matches. It tests the saved recommendations on fresh
shuffles against hidden opponents and directly against each other. See
`reports/search/refinement/summary.json` for the scores and the variations
tested. The [ten-board study](reports/strategies/adaptive-refinement.html)
also includes repeat searches on three boards and a follow-up on First Game.

### Reproduce earlier comparisons

[See what the expanded generator found](reports/strategies/engine-generation.html).
Use `--blind --original-plans` to replay the generator before complete engines with the
current rival evaluation. To compare generators with the same opening
screen and game budget, run

```bash
PYTHONPATH=. python scripts/benchmark_blind_search.py --compare-generators --seed 2101 --workers 8
```

The comparison saves the number of added candidates, scores against each
hidden opponent and direct matches in `reports/search/generators/summary.json`.

[Compare the two ways of ranking decks](reports/strategies/rival-evaluation.html).
Use `--blind --money-shortlist` to replay the previous ranking with deck plans.
To compare the two evaluators on identical opening rounds, run

```bash
PYTHONPATH=. python scripts/benchmark_blind_search.py --compare-evaluators --seed 1101 --workers 8
```

Both methods finish selecting and exporting players before the benchmark
loads the named opponents. It tests the saved recommendations against
the hidden players and against each other, including any baseline fallbacks.
See `reports/search/evaluators/summary.json` for the scores and paired intervals.

Omit `--compare-evaluators` and `--seed` to reproduce the
[original ten-board blind benchmark](reports/strategies/blind-strategy-search.html)
in `reports/search/blind/`. That comparison keeps the earlier ranking for
the deck plans and compares them with the classic generator.

## Development

Install the package with its development and reinforcement-learning dependencies:

```bash
python -m pip install -e '.[dev,rl]'
pytest -q
python -m ruff check .
python scripts/ensure_pytest_collection.py
python scripts/check_catalog.py
```

CI runs the reinforcement-learning tests as well as the core simulator tests.
For local work without reinforcement learning, install `.[dev]`; tests under
`tests/rl/` are omitted when Torch or Gymnasium is unavailable. Ruff's shared
configuration enables all Pyflakes checks, including unused and shadowed names.

[Simulator audit and experiment replay](docs/simulator-audit.md) covers the
publisher rules checked, automated regression games, the private local game
archive and how to replay results affected by a card fix.

Card-conservation regressions use [the shared inventory checker](dominion/game/invariants.py)
to count normal Supply piles, declared physical player zones, and trash without
ownership deduplication. Pending Duration instructions are references, including
references to a source now owned by someone else. The fixtures explicitly check
physical card identities, ownership, and single returns as well as total counts;
setup-only cards and other global decks require separate inventory support.
The checker retains physical identities between transitions, allowing new cards
when Supply decreases and removed cards when the engine marks a Supply return.
After `copy.deepcopy(state, memo)`, pass `copy_memo=memo` to `check` to verify
the exact copied identities before continuing checks on the copy.

Run the focused gain, replay, and ownership-transfer checks with:

```bash
python -m pytest -q tests/test_gain_from_supply.py tests/test_card_conservation.py
```

The replay cases use fixed seeds and check each transition and individual
Duration callback. Failure notes include the seed, operation, phase, turn, and
player; use the exact test node ID reported by pytest to reproduce a case.

For card-effect implementation, see [Gaining cards from the Supply](docs/supply-gains.md)
for the shared gain operation and migration guidance.

Strategy conditions must return a truth value or raise an error. A broken
condition raises `StrategyDecisionError` with its strategy and rule context;
training rejects the failed evaluation instead of silently trying the next
rule. Decision-observer failures also invalidate an evaluation, so incomplete
decision statistics cannot be mistaken for a successful run.

Predicate signatures conservatively describe structure within the current
runtime; they do not prove that two arbitrary Python functions are equivalent.
Source-tagged rules use their declared source. Custom predicates include code,
defaults, annotations and preserved function metadata, closures, referenced
globals, function/partial attributes, and local class/instance state. Containers and callables retain reference topology,
including unordered cycles. Strings and bytes also retain aliases when reachable
code observes identity with `is`, `id`, or `operator.is_`/`is_not`; value-only code
ignores incidental scalar sharing. Numeric scalars use value identity because
pickle does not preserve their object identity. Reflection and dynamically
generated identity tests need an explicit source signature. Imported symbols use the shared runtime's module and qualified name;
interpreter-generated class bookkeeping is excluded. If serialization changes
observable reference topology, the transported predicate can have a different
signature. Custom metaclasses and subclasses of the supported scalar, container,
partial, descriptor and module types are rejected with
`UnsupportedConditionFingerprint`; they must declare a predicate `_source`
signature that includes every behavior-controlling parameter. Exact standard-library `Counter` values are supported without custom attributes
(their pickle reducer drops attribute state);
standard imported enums remain shared runtime symbols. Fingerprints are not a cross-version
checkpoint format.

Structural encoding accepts exact built-in scalars/containers, Python functions
and bound methods, partials, method descriptors, local classes with the standard
metaclass, and plain objects using default object serialization (including
`SimpleNamespace`). Imported modules must be the registered module with an import
specification; dynamic modules require an explicit source signature. Opaque
values are restricted to exact `datetime` date/time/datetime/timedelta/timezone,
`Decimal`, `Fraction`, `range`, `slice`, and compiled regex types. They retain
reference topology; datetime/time values require a standard fixed-offset timezone.
Unknown extension types, custom object reducers, generic function type
parameters, and identity tests on function names/documentation require explicit
source signatures. Custom descriptor attributes are rejected because their
serialization discards them; put policy state in the underlying function instead. Imported symbols assume the same shared runtime, rather than independent mutable module snapshots. Code-location
reflection, custom annotation evaluators, and other dynamic introspection are
outside this structural contract. Internal graph markers use a distinct data
type so arbitrary user names cannot be mistaken for graph edges.

## Running strategies

To battle strategies:

```
python -m dominion.simulation.strategy_battle "Chapel Witch" "Big Money" --games 2
```

Strategy names contain spaces, so be sure to wrap them in quotes when invoking the command line tools.

Strategy discovery includes built-in and generated strategies from this checkout
or installed package, regardless of the current working directory. Wheels include
the generated strategies shipped with the project. A `generated_strategies/`
directory in an unrelated working directory is not searched automatically.
Generated strategy modules and their sibling imports use the shipped package,
preserving factory and class identity across discovery and direct imports. If an
unrelated `generated_strategies` package was already imported, discovery raises
an import error rather than mixing packages.

For the 544-card rules audit, see the [audit results by expansion](docs/card-rules-results.md),
[card fixes and interaction tests](docs/card-rules-follow-ups.md) and
[how to reproduce the checks](docs/card-rules-audit.md).

For reusable card decisions, strategy override hooks, and the optimization
backlog, see [Shared card decisions](docs/card-tactical-defaults.md), the
[complete card evidence inventory](docs/card-tactical-inventory.md), and the
[reaction, Investment and exile policy evaluation](reports/strategies/card-reactions-investment-and-exile-evaluation.html).

Pass `--use-shelters` to start each player with Necropolis, Hovel and
Overgrown Estate instead of three Estates.

To run every strategy against each other and produce a leaderboard:

```
python compare_all_strategies.py --games 5
```

The leaderboard will be written to `reports/strategies/leaderboard.html` by default.
The strategy catalog links to this leaderboard from both its index and each
strategy detail page. On a clean catalog build, that route shows a short prompt
to run the tournament; running the tournament replaces that prompt with the
latest results.

When using `--board`, the default output is
`reports/leaderboard_<board-name>.html`.

Example strategy comparison reports can be generated with the strategy battle
module:

```
python -m dominion.simulation.strategy_battle "Chapel Witch" "Big Money" --games 50 --output reports/chapel_witch_vs_big_money.html
```

If `--output` is omitted, reports are written to the `reports` directory with
an auto-generated filename.

## Parallel game evaluation

The simulator is single-threaded, so battles and fitness evaluation take a
`--workers` flag that plays games in worker processes (`0`, the default on
the command-line tools, means one worker per CPU; `1` keeps everything
in-process). Seeded runs give identical results either way: with common
random numbers on, every game's seed is derived from the evaluation context,
so a parallel `GeneticTrainer` reproduces the serial fitness, breakdown, and
rule-firing flags exactly. `StrategyBattle` draws one seed per game for both serial and parallel execution
from the global RNG, so `random.seed(...)` before `run_battle` makes it
reproducible too.

```
python -m dominion.simulation.strategy_battle "Chapel Witch" "Big Money" --games 400 --workers 8
PYTHONPATH=. python scripts/league_evolve.py --board boards/oslo.txt --workers 0 ...
```

In code, pass `workers=` to `GeneticTrainer` or `StrategyBattle`; call
`close()` (or use the battle as a context manager) to stop the pool early.
Strategies cross the process boundary with `cloudpickle`, so hand-written
conditions and decision hooks work unchanged.

## Game outcomes and evaluation

Battles, evolutionary training, and learning evaluation share seat-based results:
points decide the winner, followed by fewer turns taken. Equal points and equal
turns are a tie. A genuine rule ending at the turn-cap boundary takes precedence;
Fleet finishes its extra round before the outcome is scored.

Ties earn half a win in two-player evaluation. Games stopped by the turn limit
are reported as `truncated`, earn no win share for either player, and remain in
the denominator. Their unfinished score margins do not earn shaping credit.
Training averages score margins over completed games and scales shaping by the
fraction completed. Historical study artifacts and saved standings retain their
original measurements; the catalog marks outdated standings after input changes.

`StrategyBattle.run_game` returns a `PlayedGame` containing an immutable
`GameOutcome`, including scores and turns by starting seat, winning seats, and a
termination reason. Use `game.result_for(ai)` or `game.win_share(ai)` for scoring.
Legacy four-value unpacking remains supported, but its winner is `None` for both
ties and caps; callers must not infer an opponent win from that value.

Battle summaries include actual `strategy1_wins`, `strategy2_wins`, `ties`, and
`truncated` counts. Existing `strategy1_win_rate` and `strategy2_win_rate` fields
now mean wins plus half of ties divided by all scheduled games; they need not sum
to 100% when games are capped. Per-game rows include `outcome` and
`termination_reason`. The trainer exposes matching counts in
`last_eval_outcomes`, `last_population_outcomes`, `best_eval_outcomes`, and the
returned champion metrics' `outcomes` field. Existing fitness breakdown tuple
shapes remain unchanged. Calibration reports include ties and caps; their
single-run intervals use Wilson for decisive-only data and conservative Hoeffding
bounds when ties or caps occur.

Serial and worker-process battles use the same per-game seeds. Seeding Python's
random generator before `run_battle` reproduces results across worker counts;
playing those games does not consume the parent generator beyond drawing their
seeds. Direct `run_game` callers still control their own random stream.

## Board and strategy catalog

For a single learned player trained across multiple kingdoms, see
[Training a Dominion agent across kingdoms](docs/general-dominion-agent.md).
It includes imitation and league training, versioned checkpoints, and evaluation
on withheld kingdoms from a supported fifteen-card pool.

Retired strategies are omitted from default tournaments, automatic strategy
reuse, and active catalog listings. Their factories and aliases still work for
explicit comparisons, and their historical HTML pages remain available in the
[strategy archive](reports/strategies/archived-strategies.html). See the
[retirement review](reports/strategies/strategy-retirement-review.html) for the
recorded comparisons and replacement choices.

Retirement metadata lives on each factory as
`@retired_strategy(replacement="Registered Name", reason="Evidence summary")`
from `dominion.strategy.retirement`. Removing that decorator restores the
strategy to default discovery. `StrategyLoader.list_strategies(include_retired=True)`
lists every strategy; `list_retired_strategies()` lists only archived entries.
Keep baseline opponents and distinct board specialists unless their own
evaluation supports retirement.

GitHub Pages publishes the committed catalog after pushes to `main`.
The site includes the crowned owl icons, the home page, HTML under
`reports/boards`, `reports/strategies` and `reports/cards`, and the card
stylesheet. Links to supporting files point to the
same revision on GitHub. Preview the published layout locally with
`python scripts/build_pages.py /tmp/py-overlord-site` using an empty directory.

Generate linked HTML pages for every board and registered strategy:

```
PYTHONPATH=. python scripts/render_catalog.py
```

Open the [reports home page](reports/index.html) directly in your browser; no
server or internet connection is needed. It links to the
[card directory](reports/cards/index.html), the [board library](reports/boards/index.html), the
[strategy catalog](reports/strategies/index.html), the leaderboard, and the
optimal strategy coverage tracker. Board pages show a responsive grid of
cards with printed coin, debt, and potion costs, card types, landscape setup,
trait assignments, and any board-wide discount. Explicit basic piles such as
Colony and Platinum appear separately from the Kingdom. Search the board library
by board, card, or landscape name.

Each strategy links to every board that
contains all of its referenced cards and landscapes, and each board links
back to those compatible strategies.

New kingdoms use current-edition cards unless the user explicitly requests
retired cards. Historical boards remain available to reproduce past results.
The coverage goal excludes retired cards. Clear **Hide retired cards** to
inspect historical entries.

The [Kingdom card rankings](reports/strategies/card-rankings.html) compare purchase
recommendations with other cards at the same printed cost. Expand a card to see
each board and guide. A card needs ten other same-price appearances for a rank.
Five observations at the peer rate temper small samples. The 95% Wilson ranges
describe raw selection frequency and do not correct for curated board selection.

For a separate random sample, run the following from the repository root.

```bash
PYTHONPATH=. python scripts/search_random_kingdoms.py ~/dominion-random --boards 2000 --seed 20261225 --workers 8
```

This runs 2.4 million games. Each worker searches one board at a time. The first
ten results and each subsequent group of ten update `ranking.html` in the output
folder. Each seed has its own kingdom, runnable recommendation, validation data
and report. Failed simulations are logged in each seed’s `error.txt` and linked from the
report. The next seeds replace them, up to 10% extra attempts (at least ten).
Rerun with the same configuration to resume interrupted boards or add
`--report-only` to rebuild the report. Keep the same code revision when resuming.
Unlike the guide ranking, this counts named purchase targets in the strategy
that passed validation, including conditional choices. A Big Money fallback
counts as zero Kingdom targets. Neither report measures actual purchase frequency.

### Reusing card knowledge

The [strategy index](reports/strategies/index.html#card-knowledge) lists the
hypotheses that ordinary and blind challenger searches and the targeted
purchase study try alongside their existing candidates. Confidence is a
human assessment of the evidence. Match results alone determine how the
search ranks these candidates. Classic searches skip the library.
For a controlled comparison, repeat a `python -m dominion.search` command
with `--no-card-knowledge`, keeping the seed and budget fixed and using
a separate output folder.

To record a finding, add a hypothesis to
[the card knowledge library](dominion/analysis/card_knowledge.py). Include
the evidence, confidence, an optional published guide filename and a builder
that yields fresh strategies using exportable priority rules. Keep proposals
small because each extra candidate shares the screening budget. Test both
sides of its decision and the saved strategy, then regenerate the catalog.
The library is curated. Individual match results never rewrite its rules.

Guide-derived candidates check required piles and any relevant setup before
they enter the opening screen. The reported evidence belongs to the
original experiment. A simplified candidate has to earn its place again.
Each guide is linked to a proposal or listed with a reason in the
[guide review](dominion/reporting/card_knowledge_review.py). When adding
a guide, update one of those two records. To replay the four initial
hypotheses before the guide review, use revision `c8c417b3`.

Increment `KNOWLEDGE_VERSION` when changing executable proposals. Random
kingdom and purchase study manifests check this version before resuming.
Use a new output folder for a changed search. To reproduce the search just
before the library was added, use revision `fac58f0a` and the same command.
For older runs use their original revision and manifest.

### Public card results

The [simulation rankings](reports/strategies/simulation-rankings.html) compare
purchase priorities on random kingdoms using the same cost adjustment as the
[guide rankings](reports/strategies/card-rankings.html). They use only the
random sample. Debt boards and targeted comparisons appear separately on
card pages. Keep notebook smoke tests in directories named
`notebook-validation-*` so the exporter excludes them.

The [Cards section](reports/cards/index.html) includes one page per Kingdom
card. Catalog builds read the reviewed aggregate snapshot in
`scripts/data/card_results.json`. They never open a private notebook.
To update the snapshot on the machine that collects results, run

```bash
PYTHONPATH=. python scripts/export_card_results.py
PYTHONPATH=. python scripts/render_catalog.py
python scripts/check_catalog.py
```

Review the snapshot and generated changes before opening a pull request.
The exporter omits manual boards, individual games, file locations, seeds
and plan descriptions. It preserves the snapshot date when results are
unchanged and refuses to replace a larger sample. A weekly refresh proposes
updates for review. Merging the changes publishes the new totals.

### Local card notebook

Regular challenger searches, random kingdoms, Debt batches and targeted
experiments update a private SQLite archive and searchable HTML notebook
automatically after each completed search. Open
`~/.local/share/py-overlord/card-notebook/index.html` and refresh to see
new results. Use the following command to rebuild it or supply directories
containing completed searches or batch manifests to import them.

```bash
PYTHONPATH=. python scripts/card_notebook.py
PYTHONPATH=. python scripts/card_notebook.py ~/dominion-random ~/dominion-debt ~/dominion-targets
```

The notebook links local results and copies the published guide sources
for offline reading. Keep the original output folders for detailed match
links. Set `PY_OVERLORD_NOTEBOOK` to another directory for a separate
archive or to `off` to disable automatic updates. This is independent of
full game recording. Repeating a board, seed, study type, reference and
library version replaces the prior observation. Earlier batches without
hypothesis identifiers provide purchase context only.

Live confidence asks how a plan performs against Big Money. It uses the
opening screen, including losers. Within each version and random sample
type, average variants within a run, runs within a kingdom, and kingdoms
equally. A capped comparison disqualifies that screen for the idea.
Manual searches, targeted matches and finalist comparisons remain visible
but do not update confidence. Before ten kingdoms the result is preliminary.
After that a two-sided 95% Hoeffding bound above or below 50% marks the idea
supported or weakened. Overlapping ranges are inconclusive. This assumes
independent sampled kingdoms and gives no simultaneous guarantee across
ideas or repeated checks. Guide confidence and search selection stay
independent of this measure. See [agent instructions](AGENTS.md#carry-card-findings-into-future-searches)
for how to record new lessons.

### Debt and targeted purchase experiments

Run each study in its own folder. Each command below schedules 32 completed
boards per focal card. Use the same command and code revision to resume.

```bash
PYTHONPATH=. python scripts/study_card_purchases.py debt ~/dominion-debt --boards 32 --workers 2
PYTHONPATH=. python scripts/study_card_purchases.py targeted ~/dominion-targets --boards 32 --workers 2
```

Open each output folder's `index.html` for progress and per-board evidence.
Both studies draw nine other piles from the regular coin pool. The Debt study
adds exactly one eligible Debt pile and runs the ordinary blind search and
Big Money validation. It excludes Fortune (shared pile) and Mountain Shrine
(requires a Prophecy). The sample is balanced across six cards and measures
selection of a purchase target. Keep it separate from the coin-only rankings.

The targeted study tests Peddler, King's Court, Daimyo, City Quarter, Haggler,
Chapel, Mastermind and Highway. Each has its own random kingdoms. Candidates
are grouped by whether they target the purchase. Plans with observed buys
take precedence within the targeting group. Both groups screen against Big
Money for three shuffle pairs, refine for four more, and compare up to three
finalists per group against Big Money and the leading alternative for twelve
pairs per opponent. The two selected plans are fixed before validation.

For each board, the targeting plan plays 100 fresh paired shuffles against
the selected alternative and 100 different pairs against itself with the
purchase disabled. Both opponents can gain the card for free. The simulator
counts actual purchases in the Buy phase. A score of 50% is even, with
ties split. Aggregate rates weight each board equally. The intervals describe
variation across boards, without multiple-comparison correction. The search
can miss better strategies. A capped targeted game invalidates that attempt.
Failed attempts are linked and replaced with the next reserved seed, up to
ten attempts per board. Check for systematic exclusions before drawing conclusions.

The [Optimal Strategy Coverage tracker](reports/strategies/optimal-strategy-coverage.html)
tracks the goal of finding a board where buying each Kingdom card improves the
best known plan. The catalog rebuilds the card list and board matches automatically.
To log evidence, add the guide, board, strategy and deliberate purchases to
`STUDIES` in `dominion/reporting/optimal_coverage.py`. Record direct comparisons
against the same plan skipping one card in `REMOVALS`. Choose the plan and
sample size before testing on fresh seeds. Record the number of independent
seat-swapped seed pairs, wins and ties across both seats for the recommended
plan, and the full number of comparisons in that study, including unpublished
or inconclusive comparisons. Keep the raw results available for verification.

Coverage requires a one-sided 95% lower confidence bound strictly above 50%.
Each pair averages two game scores (win 1, tie 0.5, loss 0). For n pairs and
m comparisons, the Hoeffding lower bound is the mean score minus
`sqrt(log(m / 0.05) / (2 * n))`, floored at zero. The Bonferroni correction
controls false positives within a study. It does not cover repeated searches
across studies. Move prior tests to `EARLIER_TESTS` when a revised plan
supersedes the tested one. Use `NOTES` to flag other changes in a comparison.
Group guides that add no current purchase recommendation under `OTHER_GUIDES`
with the reason. Regenerate the catalog afterward.

Regenerating the catalog preserves saved tournament results. New strategies remain unranked until they participate in
a tournament. Reports show an outdated-results notice when strategies, boards,
simulation code, or dependency declarations change. Guide and presentation
changes do not invalidate standings. Older standings are recovered from their
published table and labeled as having unknown freshness until a new tournament
is run. Future tournaments embed their results and input fingerprint in the
leaderboard HTML; keep that file with the other generated pages.

The generated home page at `reports/index.html` and the board and strategy
catalog under `reports/boards/` and `reports/strategies/` are committed so they
can be browsed directly from a checkout. The board and strategy report directories
are managed by the renderer: obsolete HTML pages are removed during regeneration.
Keep custom reports elsewhere under `reports/`.

Install automatic updates once, using the Python environment with this project's
dependencies installed:

```bash
python scripts/install_catalog_hook.py
```

The pre-commit hook runs when staged changes affect catalog inputs or reports.
It renders from a temporary copy of the staged files, preserving unfinished
source edits. If generated pages change, it updates the working copies and stops
the commit with a list of files to review and stage. Retry the commit after
staging them. The hook never stages files itself and refuses to overwrite
unstaged report edits. Unrelated commits skip regeneration.

The installer respects Git's configured hooks directory and preserves an
existing pre-commit hook, printing the command to add to it instead. It records
the current Python executable, so rerun installation if that environment moves.
When Git shares hooks between worktrees, installation covers those worktrees;
branches without the catalog hook script are skipped.

Manual regeneration remains available with
`PYTHONPATH=. python scripts/render_catalog.py`. To check without changing files:

```bash
python scripts/check_catalog.py
```

Continuous integration runs this same check against a clean regeneration seeded
with the saved tournament results. It checks every generated page, including
the leaderboard and coverage tracker, and fails if the committed catalog is stale.

The check also warns about custom decision methods that have neither readable
instructions nor a docstring. Use `python scripts/check_catalog.py --strict-descriptions`
to fail on these gaps as well. Existing gaps remain warnings by default while
the catalog's custom policies are documented.

Custom policies can supply parameter-aware explanations through reporting
providers in `dominion/reporting/strategy_instructions.py`. Each provider returns
`DecisionInstructions` (an introduction and ordered steps) for the methods it
describes, reading limits and thresholds from the strategy instance. Register
the provider under the implementing class's full module and qualified name in
`_PROVIDERS`; this describes existing strategies and does not register runnable
strategies. Inherited methods reuse their explanations; overridden methods need
their own provider or docstring. Keep descriptions consistent with the policy's
control flow and test configured limits against actual choices. The renderer
escapes this plain text, shows the instructions before technical details, and
keeps source code available for inspection. Simple hooks can continue to use
their first docstring paragraph as their explanation.

## Documentation formats and migration status

Publish strategy recommendations, board guides, and strategy search findings as
HTML in the [strategy catalog](reports/strategies/index.html). Hand-authored
sources live in `dominion/reporting/curated_strategy_guides/`; the catalog renderer
copies registered guides into `reports/strategies/` and links them from the index.
See the [publishing workflow](AGENTS.md#publish-strategy-guides-as-html).
Runnable strategies remain Python. Repository instructions, developer references,
and design plans may remain Markdown.

The [Suzhou guide](reports/strategies/suzhou-groundskeeper-strategy-guide.html)
documents a kingdom designed so that Groundskeeper is the best card on it, the
searched engine that exploits it, four corrected card implementations, and the
one-field ablations that test the claim.

The [Recruiter and Kitsune guide](reports/strategies/recruiter-kitsune-strategy-guide.html)
covers the user-selected kingdom with Great Leader, corrected card interactions,
and a reproducible strategy search with independent validation.

The strategy writeup migration is complete as of September 7, 2026. The
[Tea House and Kind Emperor guide](reports/strategies/tea-house-kind-emperor-strategy-guide.html)
and [Mine and Guildhall investigation](reports/strategies/mine-guildhall-strategy-guide.html)
are published as HTML, and their Markdown duplicates have been removed. These
older strategy research narratives have also been converted, preserving their
findings, experiment tables, caveats, and source references. Their Markdown
duplicates have been removed:

| Strategy research guide | Format |
| --- | --- |
| [Hyderabad strategy search](reports/strategies/hyderabad-strategy-guide.html) | HTML guide in the strategy catalog. |
| [Lisbon strategy search](reports/strategies/lisbon-strategy-guide.html) | HTML guide in the strategy catalog. |
| [Discounted Oslo strategy search](reports/strategies/oslo-strategy-guide.html) | HTML guide with links to the existing comparison reports. |
| [Port Moresby strategy search](reports/strategies/port-moresby-strategy-guide.html) | HTML guide including results after simulator corrections. |
| [Albuquerque strategy search](reports/strategies/albuquerque-strategy-guide.html) | HTML guide: card audit, engine play-skill fixes, hand and island search, confirmation. |

Three additional HTML guides cover kingdoms built from 30 distinct cards that
were unused by the existing strategies:
[Sentry and Hunting Party](reports/strategies/sentry-hunting-party-strategy-guide.html),
[Minion and Courtier](reports/strategies/minion-courtier-strategy-guide.html), and
[Old Witch and Rabble](reports/strategies/old-witch-rabble-strategy-guide.html).
Each includes its ten-card board, a runnable best-found policy, the card-usage
audit, and reproducible tournament and validation results.

A generated strategy detail page describes the runnable strategy; it does not
automatically migrate a separate narrative's experiments and conclusions. The
catalog renderer does not convert arbitrary Markdown files to HTML.

Other retained Markdown includes the developer-facing
[Iron Barbarian implementation assessment](reports/iron_barbarian_analysis.md),
three tracked calibration reports in `reports/calibration/`, and the repository's
readmes, architecture references, and design plans. The calibration and league
scripts still emit Markdown analysis reports. These intermediate artifacts can
remain Markdown; strategy recommendations drawn from them should be published
as HTML guides.

The Tea House and Mine/Guildhall session initially created Markdown guides and
converted them after a user correction. Before the publishing rule above was
added, the agent notes required HTML catalog regeneration but did not explicitly
specify the format for hand-authored guides. That gap and the older Markdown
examples plausibly contributed to the mistake; the session transcript does not
establish the agent's reasoning. Use the explicit publishing workflow for future
guides, and keep this inventory current when adding or moving documentation.

## Adversarial league training

Evolving against a fixed panel rewards specialising against its weakest
member, which is why champions drift away from strategies that are strictly
better. `scripts/league_evolve.py` trains against a maintained opponent pool
instead: it seeds the pool with the board's assembled engine archetypes,
scores fitness with worst-case pressure, and promotes each round's champion
into the pool so the next round has to beat everything found so far.

```
PYTHONPATH=. python scripts/league_evolve.py --board boards/oslo.txt \
    --rounds 3 --generations 15 --population 24 --games-per-eval 16 \
    --compare "Oslo Workers Village Magnate Engine" --seed 1
```

`--compare` battles the final champion against registered reference
strategies (the gate), and `--control` runs the same search settings against the
hall of fame with mean aggregation. Reports are
written to `reports/league/`. See `docs/strategy-search-architecture.md`
for what the pool fixes and what is still unbuilt.

Later rounds carry the preceding champion forward and also seed from the
current league. Champion promotion uses confirmed win rates; score-margin
shaping remains available during search. Confirmation defaults to at least
100 games per opponent per candidate, with balanced seats, so its cost grows
with the opponent pool. Set `--confirm-min-games-per-opponent` on the runner
or league command to adjust that floor. A floor of `0` is useful for smoke
runs, but small confirmation budgets should not be used to claim strength
improvements. Because confirmation scales with pool size, the league and
control arms can consume different numbers of games even at identical search
settings; account for this when comparing strength per simulation budget.

## Reflective strategy proposals

An optional experiment uses GEPA (Genetic-Pareto) to read simulation feedback
and propose a validated JSON strategic plan as an additional genetic-search
seed. It compares both arms on fresh games against strong opponents and records
actual game allowances, simulation usage, and model costs. Use
`--search-game-budget` for shared hard game allowances, counting GEPA against
the assisted arm. See
[Reflective strategy search with GEPA](docs/reflective-strategy-search.md)
for installation, the Oslo experiment command, supported decisions, and budget
limits. The default reflection backend uses your Codex CLI ChatGPT subscription;
paid API access is optional. Gameplay remains ordinary compiled Python strategy rules.
The [Oslo policy coverage audit](reports/strategies/oslo-strategic-genome-coverage.html)
checks that the expanded typed policy can reproduce both strong Oslo references.
The [shared-budget benchmark](reports/strategies/oslo-reflective-shared-budget-benchmark.html)
reports the subsequent five-seed comparison and its uncertainty.
The [saved-proposal comparison](reports/strategies/oslo-reflective-proposals-and-final-recommendations.html)
isolates the original reflective proposals from the final assisted recommendations
on another fresh set of games.

## Calibration suite

`boards/calibration/` pairs boards with fixed reference players. Sanity mode
checks those players against Big Money Late Points. Evolve mode tests the
trained champion against the reference for its board. The original Big Money
player remains available by name for historical comparisons.

```
PYTHONPATH=. python scripts/calibration_suite.py --mode sanity --games 400
PYTHONPATH=. python scripts/calibration_suite.py --mode evolve --games 400
```

Evolve mode is seeded and takes `--seeds N` to run each board N times, which
turns the per-board number into a mean with an across-seed interval; pass an
earlier run's JSON as `--baseline` (or use `scripts/calibration_summary.py`)
to get a per-board Welch test and a paired test on the suite mean gap. See
`docs/calibration.md` for the board list, sources, and how to read the gap
score.
