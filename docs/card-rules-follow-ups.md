# Dominion card rule fixes and interaction tests

The [initial audit](https://github.com/jss367/py-overlord/blob/ae5bdb5e801f81bf57ed6c035eacf4893d77bb2c/docs/card-rules-results.md) flagged 107 of 544 cards. The [first round of fixes](https://github.com/jss367/py-overlord/pull/462) cleared 101, including all price and type discrepancies. The [next six behavior fixes](https://github.com/jss367/py-overlord/pull/463) bring the [current report](card-rules-results.md) to 544 matches. Each match covers the [selected examples](card-rules-audit.md#reading-the-examples) for that card.

## Six timing and ownership fixes

| Card | What changed | Additional cases tested |
| --- | --- | --- |
| [Abundance](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | Each play waits for its owner's next Action gain, then gives one Buy and three coins. | No gain across turns, a gain during start-of-turn effects, nested gains and repeated plays. |
| [Cage](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | The owner may set aside up to four cards from hand. Their next Victory gain trashes Cage. The cards return to hand at the end of that turn. | Zero cards, multiple plays, a moved Cage, a newly played Cage during gain resolution and an opponent's turn. |
| [Charm](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/empires.json#L267-L281) | Choose one Buy and two coins together or an optional different card of equal cost on the next gain this turn. The revised printing includes free gains. | Passing, expiration, multiple Charms, nested gains, exposed Supply cards, price changes, Potion and Debt. |
| [Cutthroat](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | After the attack, each play waits for any player to gain a Treasure costing at least five coins. Its owner then gains Loot. | Opponent gains, discounts, repeated plays and Loot gains that could trigger another effect. |
| [Prince](https://www.64ouncegames.com/pages/dominion-promos-rules) | The owner keeps and scores each set-aside Action. It plays from there each turn. | Declining, eligibility by type and current cost, multiple targets, and Actions that normally move or trash themselves. |
| [Search](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=6) | Emptying a whole Supply pile trashes Search and gives its owner Loot. | Split piles, non-Supply piles, removals without a gain, nested gains, multiple owners and a final Gold gained through Reap. |

The [gain handler](../dominion/game/gain_effects.py) reserves each pending effect for the triggering gain before resolving any of them. This prevents an intervening gain from taking the same effect. For new Supply gains, use `gain_from_supply`. If `take_top_supply_card` feeds a separate `gain_card` call, pass `for_gain=True` to the removal so Search joins that gain's effects. A direct count decrease without a gain needs `notify_supply_removal` after the removal.

Run the [Duration](../tests/test_duration_triggers.py), [Charm](../tests/test_charm_card.py) and [Prince](../tests/test_prince_card.py) tests alongside the audit.

```sh
python -m scripts.audit_card_rules
python -m pytest -q tests/test_duration_triggers.py tests/test_charm_card.py tests/test_prince_card.py
```

## Interactions outside the audit examples

The following tests cover the seven areas identified in the [earlier review](https://github.com/jss367/py-overlord/blob/9e91bc458a766ce0ae7c4723e14d391b2af6bf4e/docs/card-rules-follow-ups.md). They use additional game states and choices. The 544 expected examples and the saved standings are unchanged.

| Area | Behavior now checked |
| --- | --- |
| [Landing Party](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=5) | If a player's first play of a turn is a Treasure, finish its instructions before moving Landing Party to the deck. [Play tests](../tests/test_card_interactions.py) include a dual-type card, a nested play and a new turn. [Gain tests](../tests/test_gain_effect_ordering.py) keep gained Treasures in their own destinations. |
| [Animal Fair](https://www.riograndegames.com/wp-content/uploads/2020/01/Dominion-Menagerie-Rules.pdf#page=7) and [Black Market](https://www.64ouncegames.com/pages/dominion-promos-rules) | [Purchase tests](../tests/test_card_interactions.py) cover paying with an Action, discounted prices, purchase restrictions, and a simulated game end where trashing Island changes the score. Black Market lets the player play Treasures before buying or passing. The player keeps unspent coins and the regular Buy. |
| [Encampment](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/empires.json#L452-L469) | If the player skips revealing Gold or Plunder, Encampment stays set aside and owned until the start of cleanup. [Split pile tests](../tests/test_card_interactions.py) cover buying the exposed Plunder and returning Encampment before checking for a three-pile loss. |
| [Beggar](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-DarkAges.pdf#page=5), [Patron](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/renaissance.json#L507-L524) and [Tracker](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/nocturne.json#L1138-L1156) | Beggar may be discarded before an attack, including a blocked attack. The first Silver goes on the deck, the second to discard. [Patron tests](../tests/test_patron_reveals.py) distinguish explicit reveals in an Action phase from draws and private looks. They cover both players, repeated reveals and Black Market. Tracker offers a move to the deck on each eligible gain, starting with the Boon and ending at turn end. |
| [Gatekeeper](https://github.com/sgraaf/dominion-setup/blob/6a135a0e488055521a38f6c8db99b305941e8a09/src/dominion_setup/data/cards/menagerie.json#L386-L405) | [Attack tests](../tests/test_card_interactions.py) use Moat, repeated plays and overlapping attackers. Each play clears only the marks it placed on unprotected opponents. |
| [Loot](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=3) | [Pile tests](../tests/test_loot_pile.py) track two copies of each name through a shared shuffled pile, depletion, returns to the top, exchanges, cloned games and new games. [Event tests](../tests/test_plunder_events.py) cover Invasion playing the gained Loot and Prosper gaining one Loot before offering differently named Treasures. |
| Repeated plays | [Duration tests](../tests/test_duration_triggers.py) check nested Crown and King's Cache plays, Coronet, inherited Actions and a trashed target. Pending instructions still resolve after a target moves. Cleanup releases each multiplier once it has no targets to keep in play. |

The [reveal handler](../dominion/game/game_state.py) dispatches reactions to the revealing player. Use `reveal_card` or `reveal_cards` at the instruction that explicitly reveals a card. When revealing until a condition is met, hold the other cards out of reshuffles. The [Adventurer test](../tests/test_patron_reveals.py) exercises a deck with no Treasures, which previously could reveal the same card indefinitely.

The [default decisions](../dominion/ai/base_ai.py) are heuristics. Strategies can override them. Animal Fair defaults to paying money when affordable and otherwise prefers trashing a low-cost non-Victory Action. Black Market uses the normal Treasure selector. Encampment reveals when possible. Beggar reacts while Silver remains. Tracker puts Actions and Treasures other than Copper on the deck. Peril trashes the cheapest available Action.

Run the interaction tests from the repository root.

```sh
python -m pytest -q tests/test_card_interactions.py tests/test_patron_reveals.py \
  tests/test_loot_pile.py tests/test_duration_triggers.py tests/test_plunder_events.py \
  tests/test_plunder_kingdom_cards.py tests/test_gain_effect_ordering.py \
  tests/test_gain_source_destinations.py tests/test_inheritance_reserve_duration.py
```

These cases exercise selected combinations. They do not establish that every possible ordering is implemented or that an earlier tournament winner would change.

## Deciding which experiments to repeat

Use the [original leaderboard overlap](card-rules-audit.md#which-previous-results-deserve-a-rerun) to pick historical runs. With no discrepancies in the current report, rerunning the overlap command misses all previously affected cards. Start with the 14 strategies listing cards with behavior changes, especially the five listing Encampment or Plunder and three listing Supplies. Then check the other 18 with price or type changes.

Keep the old standings. For each pairing, hold the kingdom and strategies fixed, replay the same seeds on both engine revisions in both seats, and record the first changed event, final scores, winners and turn counts. Separate incomplete games. If old seeds or logs are unavailable, label the new run as a fresh comparison. A card reference alone cannot establish that a particular game's outcome changed.

## Checking the engine changes against the previous revision

A small paired check compared [the earlier engine](https://github.com/jss367/py-overlord/commit/73875e807bb32109d24d2570bb44bf64b65fa568) with the [first round of fixes](https://github.com/jss367/py-overlord/commit/ee082f66ebec02cfa9fe36460500b854abb4c765). This comparison predates the six fixes above. Of 128 fresh games, 12 changed at least one final score and two changed winner. All games finished normally. A second run on the corrected engine reproduced all outcomes, scores, turn counts and end conditions.

Both reversals occurred in games one and four of Wharf Wild Hunt Engine against Big Money. In both traces the first observed difference in plays, gains and coins came immediately after Gatekeeper. The old engine paid three coins early. In game one, Harbor Village also awarded a fourth coin. The [timing regression test](../tests/test_card_rule_corrections.py) checks that payment waits until the next start. Later differences may have contributed to the final scores.

To reproduce, use Python 3.14 with `PYTHONHASHSEED=0` on both revisions. Sort the 32 original matching strategy names alphabetically. In a single process, enumerate them from zero, call `random.seed(461 + index)` before each pairing and run `StrategyBattle().run_battle(name, "Big Money", 4)` with the default strategy-derived board. The four games alternate starting seats. For the two reversals, the pairing seed is 490. This sample checks sensitivity to engine changes. It cannot estimate the fraction of historical experiments with wrong winners.
