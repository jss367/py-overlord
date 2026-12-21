# Calibrating the search against fixed reference players

## Why this exists

When an evolved champion is mediocre, four very different things can be wrong,
and they need different fixes:

1. **Simulator bug** — a card rule is wrong, so the board plays differently
   than real Dominion (see the Hyderabad Exile bug, where one wrong rule
   flipped a seed strategy from 4% to 93% vs Big Money).
2. **Policy ceiling** — the priority-list strategy language or a hardcoded
   computer-player hook cannot
   represent the play the board demands.
3. **Search failure** — genetic search never finds a genome the strategy
   language could express.
4. **Evaluation noise** — the fitness signal was too noisy to rank candidates.

Each board has a fixed reference player selected independently of the run
being scored. The suite measures how close a champion comes to that player.
A win establishes a result for that matchup only.

## The boards

All boards live in `boards/calibration/`. Most pair one strong kingdom card
with deliberately weak support (Big Money plus one focal kingdom card),
because those have the most
settled community answers.

| Board | Reference player | What it tests |
|---|---|---|
| `smithy_bm` | Double Smithy | Big Money plus two Smithies beats straight Big Money (classic simulation result) |
| `witch_bm` | Double Witch | Witch money crushes Big Money on support-free boards |
| `chapel_witch` | Chapel Witch Classic | Chapel thinning into Witch beats unthinned Witch money |
| `gardens_workshop` | Workshop First Gardens | Prioritize uncapped Workshops for both buys and free gains before taking Gardens |
| `wharf_bm` | Big Money Wharf | Big Money with Wharf was the strongest classic focal-card strategy |
| `rebuild_duchy` | Rebuild Rush | Rebuild/Duchy (no Gold) beats money strategies outright |
| `jack_bm` | Double Jack | Double Jack was the Isotropic-era benchmark |
| `mountebank_bm` | Mountebank Money | Mountebank money is a standard strong baseline |
| `courtyard_bm` | Courtyard Money | Two Courtyards on $2–4 hands beats straight Big Money |
| `first_game` | First Game Militia Market | Militia and Market money from the First Game tournament |

The pairings live in `CALIBRATION_SUITE` in `dominion/analysis/calibration.py`.
The field `known_best` keeps its original name for compatibility. The policies
live in `dominion/strategy/strategies/`.

## How to run it

**Sanity mode** checks each reference against Big Money Late Points. This
control passes below $3 during the build, buys Duchies at four Provinces
remaining and Estates at two. The trainer uses it by default. Explicitly
requesting Big Money still selects the historical player.

A PASS requires a 95% interval entirely above 50%. WEAK means the point
estimate exceeds 50% but the interval includes parity. FAIL means the point
estimate is at or below parity. Check the reference, its opponent and the
simulation before interpreting a gap on a flagged board. The committed
[sanity report](../reports/calibration/sanity.md) uses the full board list
and the default random seed of 1.

```bash
PYTHONPATH=. python scripts/calibration_suite.py --mode sanity --games 400
```

**Evolve mode** runs the trainer on each board, then tests its champion
against the fixed reference for `--games` games.

```bash
PYTHONPATH=. python scripts/calibration_suite.py --mode evolve \
    --population 40 --generations 40 --games-per-eval 20 --games 400
```

Reports (markdown + JSON) land in `reports/calibration/`.

**Multi-seed runs** — evolve mode is seeded (`--seed-base`, default 1), so a
run is reproducible, but one trajectory says nothing about how much of its
gap is luck: on Oslo a bookkeeping change moved a gate by 14pp at a fixed
seed. Pass `--seeds N` to evolve each board N times (seeds
`seed-base .. seed-base+N-1`). The report then shows, per board, the mean
champion win rate over seeds, the across-seed standard deviation, a
Student-t interval on that mean, and a gap taken on the mean; the verdict
is `UNRESOLVED (N seeds)` when the interval straddles 50%. The JSON holds one
record per (board, seed) and is checkpointed after every run, so a sweep
that dies part-way is still readable.

```bash
PYTHONPATH=. python scripts/calibration_suite.py --mode evolve --seeds 4 \
    --population 30 --generations 30 --games-per-eval 15 --games 400 \
    --output-dir reports/calibration/<label>
```

To judge a pipeline change, run the same budget before and after and pass
the earlier JSON as `--baseline` (or use `scripts/calibration_summary.py` on
two saved reports). The comparison adds a per-board Welch test on the
across-seed win rates and a paired t-test over boards on the suite mean gap.
Boards whose reference player changed are excluded from both comparisons.
With one seed per arm the per-board test cannot be resolved. The
`n=1` numbers in the tables below should be read with that in mind.

## How to read the numbers

Per board, the **gap** is how many percentage points the champion's win rate
against the reference falls below 50. Average those gaps for the **mean gap**.

- **0** — champions tie or beat every reference on the measured games.
- **small (≤5)** — search is close; tuning (budgets, seeds, vocabulary) may
  close it.
- **large on specific boards** — read those boards' verdicts. A big gap on
  `chapel_witch` or `gardens_workshop` but not on the focal-card boards points at
  representation/play-skill limits (trash policy, gainer play) rather than
  general search failure.

When comparing pipeline changes, run evolve mode before and after with the
same settings and compare mean gaps; the JSON output is meant for exactly
that kind of regression tracking.

## Changes to the benchmark

The historical Gardens results used ten Gardens. Two-player games now start
with eight. The old Gardens Workshop Rush bought Gardens first and capped
Workshops at three. Its historical win rate does not describe the current
simulation. The First Game reference also changed after the existing
Militia Market player beat Smithy Militia in direct play. Both earlier
players remain registered for reproducing older runs.

The following evolution results predate those changes. Compare future runs
using the same game rules, budget, reference players and random seeds.

## First results (2026-07-04)

Baseline run: population 30, generations 30, games-per-eval 15, 400
confirmation games, out-of-the-box trainer settings (Big Money panel).
The historical mean gap was 4.7 percentage points, with champions behind on
four of ten boards. The original table remains in `reports/calibration/evolve.md`.

- **Representability failure — `rebuild_duchy` (32.8%).** The Rebuild rush
  needs "buy Duchy over Gold, unconditionally"; the structured genome's
  greening block always gates Duchy behind `provinces_left <= 3..6` (both at
  init and in the re-gate vocabulary in `structured_genome.py`), so the
  known-best plan is outside the search space entirely. Fix: widen the
  greening-gate vocabulary. `chapel_witch` (44.0%) is likely related — the
  vocabulary has no "buy exactly one Chapel on turns 1-2" shape (turn-gated
  picks exist but the trainer must find cap-1 + early-turn + Chapel jointly).
- **Objective failure — `witch_bm` (40.5%), `smithy_bm` (41.8%).** Both
  archetypes are fully representable (a capped kingdom pick over a money
  backbone), yet champions trained against the Big Money panel converge to
  something that beats Big Money without matching the tuned focal-card mirror.
  Fixed weak panels give no gradient toward mirror-optimal play; this is the
  motivation for a coevolution / champion-pool outer loop.
- **Historical wins** on `gardens_workshop` (93.2%) and `courtyard_bm`
  (57.8%) describe the old matchups. The Gardens result cannot establish
  the strength of the current rush under the corrected pile size.

## Widened greening-gate vocabulary (2026-07-05)

First measured pipeline change: the structured genome's gate vocabulary
gained an ungated-Duchy option (25%), a pile-pressure Estate gate
(`empty_piles >= 1-2`, 25%), and an opener shape for kingdom picks
(`max_in_deck 1 AND turn <= 2-4`, 15%). Same run settings as the baseline;
full table in `reports/calibration/evolve_v2_widened_gates.md`.

- **Both representability targets closed**: rebuild_duchy 32.8% → 46.2%
  (gap 17.2 → 3.8pp) and chapel_witch 44.0% → 64.2% (gap 6.0 → 0; the
  champion beats the reference with triple-Witch money and clean greening).
  Attribution is partial — the rebuild champion used the widest Duchy gate
  plus a Rebuild cap of 6 rather than the fully ungated rule — but the rush
  shapes are now inside the search space either way.
- **BM+X money boards wobbled** (smithy_bm 41.8% → 25.0%, wharf_bm 46.5%
  → 40.8%): partly wider-vocabulary noise, mostly single-run GA variance —
  a smithy_bm re-run on identical settings scored 39.0%, a 14pp swing
  between seeds. Per-board single-run numbers are ±8pp; treat mean gap
  across all 10 boards as the signal, and re-run anomalies before reacting.
- These wobble boards are all in the objective-failure class (fixed Big
  Money panel gives no gradient toward mirror-optimal BM+X), which is the
  next work item — a coevolution/champion-pool outer loop.

## Caveats

- The known-best strategies are strong reference points, not proofs of
  optimality. A champion beating one is a good sign, not a guarantee.
- Known-best play still flows through the same computer-player hooks as everyone
  else (e.g. Jack of All Trades' hardcoded trash/discard choices). A weak hook
  can affect both strategies, but not necessarily equally: the strategy that
  buys or invokes the card more often may be hurt more. Interpret sanity-mode
  margins involving such hooks with caution.
- 400 games resolves ~5pp differences; use 1000+ for finer comparisons.

## Representation update (2026-07-10)

The structured search representation now uses typed opening, build, economy,
greening, and endgame modules. The Rebuild plan, an exact early single-card
opening, and score-aware third-pile endings are directly representable and
covered by tests. See `docs/strategy-search-architecture.md`.

The first-results table above remains the historical baseline. It should not
be overwritten by a small smoke run; the next comparable run must use the same
30-individual, 30-generation, 15-game evaluation budget and 400 confirmation
games.
