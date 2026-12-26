# Repository instructions for agents

Read [CLAUDE.md](CLAUDE.md) for strategy discovery, catalog regeneration, and
validation instructions.

## Use current-edition cards on new boards

Exclude cards removed in later editions when designing, sampling, or revising
kingdoms unless the user explicitly requests them. This includes extra setup
cards such as Riverboat targets. Use the shared list in
`dominion/cards/editions.py`. Preserve historical boards for reproducibility.
Only add a board-specific exception in `tests/test_board_editions.py` for a
retired card the user explicitly requests.

## Publish strategy guides as HTML

Write user-facing strategy recommendations, board guides, and strategy search
findings as HTML. Existing Markdown strategy writeups are legacy documents,
not examples for new work. Runnable strategies remain Python modules.

For a hand-authored guide:

1. Create the HTML source in `dominion/reporting/curated_strategy_guides/` with
   a descriptive filename and title.
2. Add its metadata to `CURATED_STRATEGY_GUIDES` in
   `dominion/reporting/strategy_pages.py`. This registers a written guide;
   runnable strategies are discovered separately by `StrategyLoader`.
3. Run `PYTHONPATH=. python scripts/render_catalog.py` to publish the guide
   under `reports/strategies/` and link it from the strategy index. Follow
   the catalog maintenance instructions in `CLAUDE.md`; saved tournament standings are preserved automatically.
4. Verify the source and published guide match and the index links to it.
   Link the published HTML in the final response.

Edit the packaged source when updating a guide; catalog regeneration overwrites
the published copy. Do not create a parallel Markdown guide. When converting a
legacy writeup, preserve its findings, evidence, and reproduction commands,
update incoming links, and remove the superseded Markdown after verification.

Markdown remains appropriate for repository instructions, developer documentation,
design plans, and intermediate machine-generated analysis. When presenting that
analysis as a strategy recommendation, publish an HTML guide in the catalog.

See [documentation formats and migration status](README.md#documentation-formats-and-migration-status)
for the converted guides and retained developer documentation. Generated strategy
detail pages do not automatically include or replace separately written research
narratives.

## Carry card findings into future searches

Before investigating a card, check its entry in the local card notebook
(`PYTHONPATH=. python scripts/card_notebook.py` prints the path), its linked
guides and the hypotheses in `dominion/analysis/card_knowledge.py`.

For each investigation, record what transferred, what failed and which
kingdom features or opponents mattered. Publish the evidence in the HTML
guide. Add or revise a tested, exportable candidate for each reusable idea.
If no new candidate is warranted, record the reason in
`dominion/reporting/card_knowledge_review.py`. Include the relevant cards in
the guide metadata. Check that the notebook links the evidence.

Keep alternatives in the search. Separate original guide judgments from
automatic screen scores. Review conflicting or weakened evidence before
changing the guide, scoring rules or candidate. Increment KNOWLEDGE_VERSION
for executable changes, retain the original reproduction command and
revision, and rerun the notebook and catalog checks. Use a temporary
PY_OVERLORD_NOTEBOOK directory for synthetic or diagnostic experiments.
Keep local run data out of Git.
