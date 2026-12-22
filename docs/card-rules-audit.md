# How to reproduce the 544-card rules audit

All 544 cards match the reviewed examples. The [current report](card-rules-results.md) groups results by expansion. See [card fixes and interaction tests](card-rules-follow-ups.md) for what the additional tests cover and how to reproduce them.

The initial audit on [0a6d89d6](https://github.com/jss367/py-overlord/commit/0a6d89d6d3f0ac4973315446b765991b9ef92deb) found **107 distinct cards** with differences. Of these, 68 differed in behavior and 39 differed only in price or type. The other 437 matched the selected examples. One example can expose an error. A match leaves other choices and interactions open.

## Which cards are included

The starting point was the [decision inventory at 51af2047](https://github.com/jss367/py-overlord/blob/51af2047c7e25d5e2f97d507e7a4a6e0430c280f/docs/card-tactical-inventory.md) in [the earlier review](https://github.com/jss367/py-overlord/pull/458). It had 610 registered names and 66 with a scoped review. The [coverage test](../tests/test_card_rules_audit.py) freezes those 66 exclusions so later edits to the decision inventory cannot silently shrink this audit. The selection includes individual pile members, basic cards and non-Supply cards. Landscapes and strategy quality are outside this count.

The initial simulation used the main branch revision above. Its own [decision inventory](card-tactical-inventory.md) still had nine fewer reviews. The rules examples are separate from reviews of player choices, AI wiring and how well a strategy performs.

## Reproduce and triage

Run from the repository root. The audit uses local data and restores Python's random state after each case.

```sh
python -m scripts.audit_card_rules
python -m scripts.audit_card_rules --card "Sea Chart" --card "Smithy"
python -m scripts.audit_card_rules --check
python -m pytest -q tests/test_card_rules_audit.py
python -m scripts.audit_card_rules --leaderboard reports/strategies/leaderboard.html
```

- The default and selected-card commands exit 1 for any discrepancy, including a known one. Each reported pair is ordered as expected, then observed.
- `--check` compares the generated report with the published one. The regression tests also require every example to pass, even if someone regenerates the report. A test injects an extra Buy into Smithy and a deliberately mismatched Charm example to check that both new and additional errors stay visible.
- After a verified fix, run `python -m scripts.audit_card_rules --write-report` and inspect the diff. That command only writes the report. Keep the [expected examples](../scripts/data/card-rules/examples.json) stable unless the rule or fixture itself needs correction. Add [references](../scripts/data/card-rules/references.json) and [explanations](../scripts/data/card-rules/notes.json) when documenting a new discrepancy.
- `--leaderboard` reads the saved card lists and prints the matching strategy names grouped by behavior and price or type. It leaves the standings intact.

## Which previous results deserve a rerun

At the initial revision, 32 of 138 entries on the [saved leaderboard](../reports/strategies/leaderboard.html) referenced a card in the [original findings](https://github.com/jss367/py-overlord/blob/ae5bdb5e801f81bf57ed6c035eacf4893d77bb2c/docs/card-rules-results.md). Of those, 14 referenced one with a behavior discrepancy. The table describes those historical differences. The overlap command uses the current findings. The [tournament code](../compare_all_strategies.py) records cards referenced by each strategy. It does not record a trace for each game. An opponent can introduce a card, generated cards can enter play, and a listed card may never be bought. These counts cannot estimate how many winners changed.

| Cards with behavior differences | Entries listing at least one | What to check first |
| --- | ---: | --- |
| Encampment or Plunder | 5 | Encampment gives coins in place of draws. Plunder awards Gold and misses a victory token. |
| Supplies | 3 | The Horse arrives on gain instead of on play. Repeated plays can compound the difference. |
| Beggar or Bustling Village | 2 | Check gain history and the number of cards removed from the deck. |
| Gatekeeper or Wealthy Village | 1 | Check when the coins arrive and whether three distinct Treasures earn Loot. |
| Flag Bearer, Graverobber or Snowy Village | 3 | Check extra or missing Buys and gains from the trash. |

These five groups are disjoint in this snapshot. The first two groups cover eight entries. For a [small paired check](card-rules-follow-ups.md#checking-the-engine-changes-against-the-previous-revision), we ran each of the 32 strategies against Big Money. Historical validation still requires the original pairings, seeds and seats. Preserve the old results for comparison.

## Reading the examples

The [runner](../scripts/audit_card_rules.py) exercises the production card and event handlers with fixed choices. The examples were assembled by reviewing sample traces against card instructions and checking the expected outcomes into version control. They are a partial regression baseline. A mistaken trace that survived review can still appear as a match.

- **Price and type.** Every row records the printed cost in coins, Potions and Debt, then the complete sorted type list. The standard price check uses the base cost. Several discount cards also test the effective price of Smithy. Five types originally absent from the engine accounted for 32 type differences across Loot, Reward, Prize, Gathering and Shelter cards. A missing type can matter to cards that count or restrict types.
- **Play.** The 521 playable cards start in play with the Action already spent when applicable. The usual hand contains Estate, Copper, Silver and Gold. The opponent holds five Coppers. Each 18-card deck has fifteen Coppers above a Silver, Duchy and Village. Replay cards have a Village available. The small Supply includes Village, Smithy, Laboratory and Market plus basics and case-specific piles. Hovel reacts to an Estate purchase. The Ruins entry checks the two-player pile size. The 21 remaining rows use scoring without playing the card.
- **Gain and trash.** For each of the 543 individual cards, two fresh states dispatch a gain and a trash. The player has Copper, Silver and Gold in play during the Action phase. The runner invokes the event directly, even for cards normally acquired through special procedures. This isolates triggers and destinations, bypassing purchase eligibility and pile removal. Gains exclude the triggering card itself. The trash count excludes the initial trash. Named setup exceptions include a Gladiator for Fortune, three tokens on Temple, and an Action in hand plus a Ghost pile for Haunted Mirror.
- **Timing.** All 65 printed Duration cards run through one isolated next-turn duration phase with a fresh five-card hand. This skips intervening turns and cleanup. It cannot fully check persistent effects or reactions. Separate cases cover an empty Curse pile for Coven and a Silver gain with Footpad in the Supply.
- **Scoring.** Each card is scored in a 20-card collection containing six Silvers, six Villages, three Duchies, an Estate, a Province, two Castles and the tested card. Demesne adds two Golds in hand. Distant Lands is on the Tavern mat. The runner checks the tested card's contribution, including unexpected points on non-Victory cards.
- **Measurements.** A missing numeric effect means zero. Missing gains mean none. Default destinations are discard on gain and trash on trash. Hand and resource fields are changes. Deck size, pile tokens, remaining Horses and ownership counts are absolute when checked. Loot and Ruins gains are grouped by family. The examples do not inspect every deck order, optional choice, overpay, defensive reaction, supply configuration or interaction. The fixture explicitly trashes Estate and Copper with Temple, discards zero cards on gaining Marchland and sets aside zero cards with Cage to check that an earlier gain stays in discard. It plays no extra Treasures with Black Market so the reviewed purchase uses the two printed coins. [Purchase tests](../tests/test_card_interactions.py) cover playing Treasures before buying. [Separate tests](../tests/test_duration_triggers.py) exercise storing and returning cards with Cage. The default AI supplies choices where the fixture has no override.

## Rules and editions

Costs, types and card instructions were checked using [Dominion Setup's card data](https://github.com/sgraaf/dominion-setup/tree/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards). A second check matched 515 names in [Dominion Tabs](https://github.com/sumpfork/dominiontabs/blob/b10025b1ce4a1deabe674977c82724eecabaff07/card_db_src/cards_db.json). The two type disagreements were resolved using the printed cards for [Barbarian](https://www.riograndegames.com/wp-content/uploads/2021/09/DomAllies.pdf#page=4) and [Student](https://www.riograndegames.com/wp-content/uploads/2021/09/DomAllies.pdf#page=8). Both match the simulator.

Use modern printings for retained cards, including the [Mint gain trigger](https://www.riograndegames.com/wp-content/uploads/2022/05/Prosperity2nd.pdf#page=6) and the [revised Scepter](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/renaissance.json#L611-L630). Older printings can differ. Removed cards retain their earlier rules. The results link to the relevant pages, including the original [Cornucopia and Guilds](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-GuildsCornucopia.pdf), [Hinterlands](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Hinterlands.pdf) and [promo clarifications](https://www.64ouncegames.com/pages/dominion-promos-rules).
