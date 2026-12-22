# Dominion card rule fixes and remaining interaction tests

The [initial audit](https://github.com/jss367/py-overlord/blob/ae5bdb5e801f81bf57ed6c035eacf4893d77bb2c/docs/card-rules-results.md) flagged 107 of 544 cards. The [first round of fixes](https://github.com/jss367/py-overlord/pull/462) cleared 101, including all price and type discrepancies. The six behavior fixes below bring the [current report](card-rules-results.md) to 544 matches. Each match covers the [selected examples](card-rules-audit.md#reading-the-examples) for that card.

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

These are separate gaps or risks found while reading the implementations. The isolated examples can pass without exercising them.

| Area | Next test or change |
| --- | --- |
| Landing Party | [Gain resolution](../dominion/game/gain_effects.py) currently moves both the source and a gained Treasure. Track the first card played each turn. When it is a Treasure, put Landing Party itself on the owner's deck after that play. Test an earlier Action and a Treasure gained without playing one. |
| Animal Fair and Black Market | Support trashing an Action to pay for [Animal Fair](../dominion/cards/menagerie/animal_fair.py) in purchase options, payment, strategy choices and simulated endgames. Exercise playing Treasures before a [Black Market](../dominion/cards/promo/black_market.py) purchase. |
| Encampment | When the player declines or cannot reveal Gold or Plunder, [Encampment](../dominion/cards/empires/encampment.py) returns immediately. Keep it set aside until the start of cleanup and test which split pile card can be bought in the meantime. |
| Beggar, Patron and Tracker | Add [Beggar's](../dominion/cards/dark_ages/beggar.py) optional Attack reaction with one Silver on deck and one in discard. Check [Patron](../dominion/cards/renaissance/patron.py) across reveal paths and restrict its Coffers to Action-phase reveals. Offer [Tracker's](../dominion/cards/nocturne/tracker.py) optional move to the deck for each gain that turn. |
| Gatekeeper | [Gatekeeper](../dominion/cards/menagerie/gatekeeper.py) marks every opponent directly. Route it through Attack defenses and expire only the marks created by that play. Test a protected opponent and two attackers with overlapping turns. |
| Loot | [Loot selection](../dominion/cards/plunder/kingdom_cards.py) samples names with replacement. Use one shuffled, finite pile across all sources, including Wealthy Village and Jewelled Egg. Test depletion, returns and physical copy counts. |
| Repeated plays | The Duration tests cover Crown, Coronet and King's Cache waiting for Abundance or Cutthroat where eligible. Extend them to nested plays, inherited effects and targets that move before cleanup. |

## Deciding which experiments to repeat

Use the [original leaderboard overlap](card-rules-audit.md#which-previous-results-deserve-a-rerun) to pick historical runs. With no discrepancies in the current report, rerunning the overlap command misses all previously affected cards. Start with the 14 strategies listing cards with behavior changes, especially the five listing Encampment or Plunder and three listing Supplies. Then check the other 18 with price or type changes.

Keep the old standings. For each pairing, hold the kingdom and strategies fixed, replay the same seeds on both engine revisions in both seats, and record the first changed event, final scores, winners and turn counts. Separate incomplete games. If old seeds or logs are unavailable, label the new run as a fresh comparison. A card reference alone cannot establish that a particular game's outcome changed.

## Checking the engine changes against the previous revision

A small paired check compared [the earlier engine](https://github.com/jss367/py-overlord/commit/73875e807bb32109d24d2570bb44bf64b65fa568) with the [first round of fixes](https://github.com/jss367/py-overlord/commit/ee082f66ebec02cfa9fe36460500b854abb4c765). This comparison predates the six fixes above. Of 128 fresh games, 12 changed at least one final score and two changed winner. All games finished normally. A second run on the corrected engine reproduced all outcomes, scores, turn counts and end conditions.

Both reversals occurred in games one and four of Wharf Wild Hunt Engine against Big Money. In both traces the first observed difference in plays, gains and coins came immediately after Gatekeeper. The old engine paid three coins early. In game one, Harbor Village also awarded a fourth coin. The [timing regression test](../tests/test_card_rule_corrections.py) checks that payment waits until the next start. Later differences may have contributed to the final scores.

To reproduce, use Python 3.14 with `PYTHONHASHSEED=0` on both revisions. Sort the 32 original matching strategy names alphabetically. In a single process, enumerate them from zero, call `random.seed(461 + index)` before each pairing and run `StrategyBattle().run_battle(name, "Big Money", 4)` with the default strategy-derived board. The four games alternate starting seats. For the two reversals, the pairing seed is 490. This sample checks sensitivity to engine changes. It cannot estimate the fraction of historical experiments with wrong winners.
