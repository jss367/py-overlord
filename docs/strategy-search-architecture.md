# Strategy search architecture

The solver searches complete strategic plans rather than treating an ordered
buy list as the strategy itself. Gameplay still consumes ordinary priority
rules, but search operates on typed modules and compiles them into those rules.
This keeps saved strategies readable and compatible with the simulator while
making genetic edits strategically meaningful.

## Typed strategy modules

`dominion/simulation/strategic_genome.py` defines the current modules:

- opening targets, including an exact copy count, first-gain gate and opening turn window;
- build targets, including copy count, start/end timing, dependencies, and
  their priority relative to Province, Duchy, Gold, and Silver;
- economy policy, including deliberate no-Gold rushes;
- Colony resource/commitment gates and Province, Duchy, and Estate greening policy;
- score-aware third-pile endings;
- trashing thresholds;
- action and Treasure play order;
- deck-count balancing, conditional Treasure retention, balanced Anvil gains,
  and main-phase multiplier payload protection.

The compiler attaches the typed genome to an ordinary `BaseStrategy` as
`_strategic_genome`. Semantic mutation changes one of the modules and then
recompiles the phenotype. Semantic crossover exchanges whole modules between
parents. Hand-written or older generated strategies are conservatively
promoted when their rule lists round-trip through the typed compiler exactly.
Other list-driven strategies use the structured list operators.

### Hand-written policies and exports

Some strategies choose buys in Python and publish priority lists for the
catalog. Editing those lists can leave every decision unchanged. These
strategies declare `parameter_limits` for the integer constructor arguments
that control their decisions. The trainer changes caps and thresholds by one
within each declared range. A positive mutation rate produces at least one
edit when eligible fields exist. Values outside the range, such as 99 for
unlimited purchases, stay fixed. Ordered `targets` lists retain their card
order while each cap can change independently.

`strategy_parameters()` supplies the complete constructor arguments,
including the board identifier when required. Rebuilding the child also
refreshes derived card limits and resets per-game counters. Crossover mixes
these settings only within the same policy class and board. A strategy that
requires a specific supply pile for its hooks can declare
`required_kingdom_cards` to exclude incompatible reuse candidates.

The exporter rebuilds the seed and restores every decision list. Conditions
without a portable rule expression must match a predicate on that seed.
Their generated references depend on the seed module and its rule order.
Keep the source revision with a saved winner for reproducible play. The
exporter constructs the generated player and compares its fingerprint with
the cleaned winner before writing a file. The runner validates that rebuilt
player on seat-swapped game pairs and reports the weakest matchup alongside
the mean. The panel still includes training opponents, so an independent
benchmark is needed to measure improvement.

The initial representability targets are all covered directly:

- one Chapel during the first two turns;
- two Rebuilds followed by unconditional Duchies, with Gold disabled;
- an Estate that takes the third pile only when it ends the game without
  falling behind.

The schema 2 Oslo audit also encodes the Refined and Multi Colony references
as fresh base strategies. The [published coverage audit](../reports/strategies/oslo-strategic-genome-coverage.html)
records decision equivalence and its finite-state limitations. Schema 1 remains
available for the earlier reflective pilot; new search runs use schema 2.

## Validation standard

Every community reference strategy in the calibration suite should be
expressible without a custom Python decision hook. A representability test is
required before interpreting a poor calibration result as a search failure.

Small calibration runs are useful for detecting crashes and degenerate search
dynamics, but not for comparing strategy strength. The published baseline used
30 individuals, 30 generations, 15 screening games, and 400 confirmation
games. Comparisons against it must use an equivalent budget and fixed seeds.

## Adversarial league training

Fitness against a fixed opponent average is the binding constraint on this
search, diagnosed twice independently: the BM+X calibration boards stay behind
their community-known best because a Big-Money panel gives no gradient toward
mirror-optimal play, and on Oslo, evolving *from* the winning engine topology
against the weak panel drifted away from it. In both cases the search was not
punished for abandoning a better strategy, because nothing in the panel could
exploit the abandonment.

`dominion/simulation/adversarial_league.py` replaces the hall of fame with a
maintained pool that fixes the three properties that let this happen:

- **Worst-case aggregation.** `aggregate_fitness` blends the panel mean with
  the mean of the worst half (a CVaR — pure `min` over a screening budget is
  mostly deck luck). Under a plain mean, a specialist going 70/40 outscores a
  balanced 55/50; with worst-case weight the ordering flips. The
  `worst_case_weight` trainer knob defaults to 0, preserving legacy behavior.
- **Retention by difficulty, not recency.** `hall_of_fame[-size:]` keeps the
  newest champions, so a drifting lineage fills the pool with its own drift.
  `AdversarialLeague.prune` evicts the member the champion beats most
  convincingly — an opponent you beat 90% of the time supplies no gradient.
  Members that have never been faced are never evicted.
- **Outside reference opponents.** `build_seeded_league` pre-loads the board's
  assembled engine archetypes (and any named reference strategies), so the
  pool holds topologies the run did not invent and cannot quietly abandon.

`scripts/league_evolve.py` runs the outer double-oracle loop: each round
evolves a best response against the current pool, then promotes it into the
pool. A round whose champion re-derives an existing member is the convergence
signal. `--control` uses the same search settings against the hall of fame with
mean aggregation; compare actual simulation costs as well as results because
confirmation budgets scale with pool size. `--compare` battles the final
champion against registered reference
strategies as the gate.

Still unbuilt from the original plan: the full cross-play matrix over pool
members, weighted mixture sampling (opponents are currently faced uniformly),
and a significance test gating retention rather than a point estimate of
difficulty.

### Continuing search across rounds

After the first round, the preceding champion is injected into the next
population, followed by distinct members of the current league. The control
arm also carries its preceding champion, so a comparison does not confuse
opponent-pool improvements with random restarts. Exact seeds take precedence
over mutated neighbors when the population cannot hold both.

League membership, export verification and trainer confirmation share a
fingerprint of the decision lists, custom hook implementations, constructor
settings and tactical policies. Predicates use canonical rule expressions
or a structural digest of the callable and its captured values. Copies of
the same gate deduplicate while different thresholds remain distinct. The
fingerprint is intended for comparisons within one run.

### Champion confirmation

Screening and refinement retain optional score-margin shaping. Champion
replacement uses confirmed per-opponent win rates with the configured mean
or worst-case aggregation. A larger victory-point margin cannot compensate
for a worse confirmed win-rate score; equal scores retain the incumbent.
The old `confirm_slack` argument remains accepted for compatibility but no
longer discards challengers based on shaped screening scores.

Confirmation defaults to at least **100 games per opponent per candidate**.
`confirm_games` remains a lower bound on the total; the effective budget is
rounded up so every opponent receives the same even number of games. This
preserves complete seat-swapped pairs and scales as the pool grows. Pool
rebasing uses the same budget rule. Screening budgets retain their existing
total-game semantics.

For example, a 20-game screening budget formerly implied 80 confirmation
games total. With six opponents, the default now confirms each candidate on
600 games. This costs more simulation time. The runner and league CLI expose
`--confirm-min-games-per-opponent`; Python callers use
`confirm_min_games_per_opponent`. Set the floor to zero for cheap smoke runs;
confirmation still rounds up to equal seat pairs. Training metadata reports
`confirmation_games`, the current total per candidate, and `promotion_score`,
the aggregate confirmed win rate, separately from shaped `fitness`.

This sampling floor is not a statistical significance gate. Small observed
differences can still be noise. Strength claims require independent matchups
and multiple search seeds, with actual evaluation cost accounted for when
comparing the old and new pipelines.

## Card capabilities and board-derived engine archetypes

`dominion/analysis/card_capabilities.py` layers a hand-annotated override
table over static card stats, so dynamic cards (Magnate's per-Treasure draw,
Bank's per-Treasure coins, King's Court's triple play) classify into their
real roles instead of reading as all-zero terminals. `KingdomInfo` role
classification and the structured-genome deck caps both consume it; village
and draw caps now reach deep-engine counts (up to 7-8 copies).

`dominion/analysis/engine_archetypes.py` treats engines as a slot-filling
problem over those capabilities: a village and a draw source form the core,
with payload, multiplier, gainer, and +buy support attached when the kingdom
offers them. Each role-complete combination becomes one fully assembled
island seed with aggressive core counts and delayed greening. Seeding the
*finished* engine is the point: partial engines lose to money, so ordinary
selection can never assemble one from mutation (the fitness-valley failure
that made the Oslo board's winning engine unfindable without a human hint).

The rediscovery standard for this layer lives in
`tests/test_engine_archetypes.py::TestOsloRediscovery`: with the strategy
library hidden (`--no-library` in `scripts/island_evolve.py`, or
`reuse_top_k=0`), the board-derived seeds alone must reproduce the
Workers' Village/Magnate topology on Oslo and beat Big Money before any
evolution. Apply the same standard to future boards whose best strategy
the search initially missed: encode the board, hide the library, and
require the enumerator to produce a competitive seed of the right shape.

## Optional reflective proposals

`scripts/reflective_evolve.py` adds a GEPA-proposed typed strategy seed to the
existing genetic search and compares it with a control using the same trainer
settings and board-derived engines. Reflection reads actual game traces and
per-opponent feedback; strict JSON decoding constrains proposals to the current
compiler. Pareto selection preserves matchup specialists, while final seed
selection uses the league's worst-tail objective on validation games. Held-out
games never select a candidate. See
[Reflective strategy search with GEPA](reflective-strategy-search.md) for the
evaluation contract, shared-game allowances, legacy additional-compute mode, and
representability limits. `SimulationBudget` preflights complete evaluations in
serial and worker paths. The runner reserves recommendation-selection games,
stops before incomplete generations, then spends remaining whole pair blocks
on balanced selection. Fresh evaluation uses a separate fixed budget.
