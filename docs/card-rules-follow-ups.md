# Dominion rules that still need engine work

The [initial audit](https://github.com/jss367/py-overlord/blob/ae5bdb5e801f81bf57ed6c035eacf4893d77bb2c/docs/card-rules-results.md) flagged 107 of 544 cards. After the first round of fixes, 101 of those cards match their reviewed examples. All seven price differences and all 52 type differences cleared. Of the 68 cards with behavior differences, 62 now match. These counts overlap. The [live report](card-rules-results.md) tracks the remaining differences.

## Six failing examples

Run `python -m scripts.audit_card_rules --card "Cage"` with any name below. Each case needs tests where its trigger occurs and where it never occurs. Also test two copies, two plays of one copy and a nested gain. An effect waiting for the next event must reserve that event before a nested effect can claim it.

| Card | Failure to reproduce | What a fix needs to handle |
| --- | --- | --- |
| [Abundance](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | Start the next turn without gaining an Action. The player gains Loot. | Keep each play pending across turns. Give its owner one Buy and three coins exactly once when that owner next gains an Action. Remove the Loot award. |
| [Cage](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | Play after gaining Gold. The Gold moves from discard to Cage and comes back at the next start. | Let the owner set aside up to four cards from hand. On the owner's next Victory gain, trash Cage and schedule those exact cards for the end of that turn. Cover choosing zero and losing track of the source. |
| [Charm](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Empires.pdf#page=8) | Play with Silver available. The current menu offers an immediate Silver and a copy of the next purchase. | Offer one Buy and two coins together, or wait for the owner's next gain this turn. The latter permits a differently named Supply card at the same current cost, including Potion and Debt. Test free gains, price changes, declining and expiration. |
| [Cutthroat](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=4) | The next turn awards Loot without anyone gaining a qualifying Treasure. | Watch all players' gains. Give the owner Loot immediately on the first Treasure costing at least five coins. Test a discounted Treasure and a qualifying gain by an opponent. |
| [Prince](https://www.64ouncegames.com/pages/dominion-promos-rules) | Set aside one of two Villages. The ownership count falls to one. | Track each play's set-aside card as owned for counting and scoring. Allow declining. Exclude Durations and Commands and enforce the full cost limit. Replay without moving or duplicating the physical card. |
| [Search](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf#page=6) | Start the next turn without emptying a pile. The player gains Loot. | Observe the next transition of a whole Supply pile to empty, including removals outside purchases. Trash Search and gain Loot once. An empty Horse pile or an exhausted upper half of a split pile must leave Search waiting. |

Start with [gain resolution](../dominion/game/gain_effects.py) for Abundance, Cage, Charm and Cutthroat. Search also needs pile removal events. For Prince and Cage, check [physical ownership](../dominion/game/player_state.py) and [cleanup](../dominion/game/cleanup.py) before relying on score comparisons.

## Interactions outside the six failures

These are separate gaps or risks found while reading the implementations. The isolated examples can pass without exercising them. They are outside the six-card count.

| Area | Next test or change |
| --- | --- |
| Landing Party | [Gain resolution](../dominion/game/gain_effects.py) currently moves both the source and a gained Treasure. Track the first card played each turn. When it is a Treasure, put Landing Party itself on the owner's deck after that play. Test an earlier Action and a Treasure gained without playing one. |
| Animal Fair and Black Market | Support trashing an Action to pay for [Animal Fair](../dominion/cards/menagerie/animal_fair.py) in purchase options, payment, strategy choices and simulated endgames. Exercise playing Treasures before a [Black Market](../dominion/cards/promo/black_market.py) purchase. |
| Encampment | When the player declines or cannot reveal Gold or Plunder, [Encampment](../dominion/cards/empires/encampment.py) returns immediately. Keep it set aside until the start of cleanup and test which split pile card can be bought in the meantime. |
| Beggar, Patron and Tracker | Add [Beggar's](../dominion/cards/dark_ages/beggar.py) optional Attack reaction with one Silver on deck and one in discard. Check [Patron](../dominion/cards/renaissance/patron.py) across reveal paths and restrict its Coffers to Action-phase reveals. Offer [Tracker's](../dominion/cards/nocturne/tracker.py) optional move to the deck for each gain that turn. |
| Gatekeeper | [Gatekeeper](../dominion/cards/menagerie/gatekeeper.py) marks every opponent directly. Route it through Attack defenses and expire only the marks created by that play. Test a protected opponent and two attackers with overlapping turns. |
| Loot | [Loot selection](../dominion/cards/plunder/kingdom_cards.py) samples names with replacement. Use one shuffled, finite pile across all sources, including Wealthy Village and Jewelled Egg. Test depletion, returns and physical copy counts. |
| Repeated plays | Exercise Coronet, Crown and King's Cache with Duration targets. Check the number of future instructions, the replaying card's cleanup turn and physical ownership after moving a target. Include inherited effects. |

## Deciding which experiments to repeat

Use the [original leaderboard overlap](card-rules-audit.md#which-previous-results-deserve-a-rerun) to pick historical runs. Rerunning the overlap command against today's smaller failure list misses previously affected cards. Start with the 14 strategies listing cards with behavior changes, especially the five listing Encampment or Plunder and three listing Supplies. Then check the other 18 with price or type changes.

Keep the old standings. For each pairing, hold the kingdom and strategies fixed, replay the same seeds on both engine revisions in both seats, and record the first changed event, final scores, winners and turn counts. Separate incomplete games. If old seeds or logs are unavailable, label the new run as a fresh comparison. A card reference alone cannot establish that a particular game's outcome changed.

## Checking the engine changes against the previous revision

A small paired check compared [the engine before these fixes](https://github.com/jss367/py-overlord/commit/73875e807bb32109d24d2570bb44bf64b65fa568) with the corrected engine. Of 128 fresh games, 12 changed at least one final score and two changed winner. All games finished normally. A second run on the corrected engine reproduced all outcomes, scores, turn counts and end conditions.

Both reversals occurred in games one and four of Wharf Wild Hunt Engine against Big Money. In both traces the first observed difference in plays, gains and coins came immediately after Gatekeeper. The old engine paid three coins early. In game one, Harbor Village also awarded a fourth coin. The [timing regression test](../tests/test_card_rule_corrections.py) checks that payment waits until the next start. Later differences may have contributed to the final scores.

To reproduce, use Python 3.14 with `PYTHONHASHSEED=0` on both revisions. Sort the 32 original matching strategy names alphabetically. In a single process, enumerate them from zero, call `random.seed(461 + index)` before each pairing and run `StrategyBattle().run_battle(name, "Big Money", 4)` with the default strategy-derived board. The four games alternate starting seats. For the two reversals, the pairing seed is 490. This sample checks sensitivity to engine changes. It cannot estimate the fraction of historical experiments with wrong winners.
