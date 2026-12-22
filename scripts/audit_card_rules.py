"""Run isolated rules examples against the reviewed card audit table."""

import argparse
from collections import Counter
import inspect
import json
from pathlib import Path
import random

from dominion.ai.base_ai import AI
from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "scripts/data/card-rules"
OUTPUT = ROOT / "docs/card-rules-results.md"


class AuditPlayer(AI):
    """Fixed choices for repeatable probes, including incorrectly offered options."""

    strategy = None
    name = "Audit player"

    def choose_card_to_trash(self, state, choices):
        return choices[0] if choices else None

    def choose_cards_to_discard(self, state, player, choices, count, *, reason=None):
        if reason == "marchland":
            return []
        return super().choose_cards_to_discard(state, player, choices, count, reason=reason)

    def choose_buy(self, state, choices):
        for name in ("Gold", "Silver", "Village", "Estate", "Copper"):
            for card in choices:
                if card and card.name == name:
                    return card
        return None

    def choose_action(self, state, choices):
        return next((c for c in choices if c), None)

    def choose_treasure(self, state, choices):
        return next((c for c in choices if c), None)

    def choose_black_market_treasure(self, state, player, choices, revealed):
        # Keep the reviewed purchase at the printed two coins.
        return None

    def choose_treasures_to_set_aside_for_crypt(self, state, player, treasures):
        return treasures

    def choose_cards_to_set_aside_for_cage(self, state, player, hand):
        # Decline storage to isolate the erroneous removal from discard.
        return []

    def choose_charm_option(self, state, player, options):
        # Expose an illegal immediate gain if offered, otherwise take money.
        return "gain" if "gain" in options else "coins"

    def choose_black_market_purchase(self, state, player, choices):
        return next(c for c in choices if c.name == "Moat")


def cards(*names):
    return [get_card(n) for n in names]


def setup(name, types=()):
    state = GameState(players=[PlayerState(AuditPlayer()), PlayerState(AuditPlayer())])
    state.log_callback = lambda *_: None
    player, opponent = state.players
    for seat in state.players:
        seat.game_state = state
        seat.deck = cards("Village", "Duchy", "Silver", *(["Copper"] * 15))

    kingdom = cards("Village", "Smithy", "Laboratory", "Market")
    if name in {
        "Cultist",
        "Bandit Camp",
        "Marauder",
        "Pillage",
        "Rats",
        "Hermit",
        "Urchin",
        "Death Cart",
        "Fool",
        "Druid",
        "Vampire",
        "Leprechaun",
        "Tormentor",
        "Devil's Workshop",
        "Exorcist",
        "Tournament",
        "Pixie",
        "Wild Hunt",
        "Temple",
        "Farmers' Market",
        "Tools",
        "Experiment",
        "Wealthy Village",
    }:
        kingdom.append(get_card(name))
    if name == "Bat":
        kingdom.append(get_card("Vampire"))
    if name == "Ruins":
        kingdom.append(get_card("Cultist"))
    state.setup_supply(kingdom)
    state._setup_nocturne_extras(kingdom)
    state.boons_deck = ["The Field's Gift", "The Mountain's Gift", "The Sea's Gift"]
    state.hex_deck = ["Bad Omens"]
    if name == "Druid":
        state.druid_boons = ["The Sea's Gift", "The Flame's Gift", "The Forest's Gift"]
        state.boons_deck = []
    if name == "Black Market":
        state.black_market_deck = ["Moat", "Festival", "Witch"]
    if name in {
        "Cavalry",
        "Paddock",
        "Horse",
        "Supplies",
        "Livery",
        "Hostelry",
        "Scrap",
    }:
        state.supply["Horse"] = 29 if name == "Horse" else 30
        state.non_supply_pile_names.add("Horse")
    if name == "Small Castle":
        state.supply["Haunted Castle"] = 1
    if name == "Smugglers":
        opponent.gained_cards_last_turn = ["Silver"]
    if name == "Counting House":
        player.discard = cards("Copper", "Copper", "Estate")
    if name == "Riverboat":
        state.riverboat_set_aside = get_card("Festival")
    if name == "Monastery":
        player.gained_cards_this_turn = ["Silver"]
        player.cards_gained_this_turn_count = 1
        player.discard = cards("Silver")
    if name == "Golem":
        player.deck[2] = get_card("Village")
    if name == "Graverobber":
        state.trash = cards("Gold")
    if name == "Necromancer":
        state.trash = cards("Village")
    for source, remaining in (("Bat", 9), ("Madman", 9), ("Spoils", 14)):
        if name == source:
            state.supply[source] = remaining
            state.non_supply_pile_names.add(source)
    if name == "Wish":
        state.supply["Wish"] = 11
        state.non_supply_pile_names.add("Wish")

    player.hand = cards("Estate", "Copper", "Silver", "Gold")
    opponent.hand = cards(*(["Copper"] * 5))
    if name in {
        "Disciple",
        "King's Court",
        "Throne Room",
        "Procession",
        "Prince",
        "Crown",
        "Coronet",
    }:
        player.hand[0] = get_card("Village")
    player.actions = 0
    card = get_card(name)
    state.phase = "action"
    if "action" in types:
        player.actions_this_turn = player.actions_played = 1
    elif "treasure" in types:
        state.phase = "treasure"
    elif "night" in types:
        state.phase = "night"
    player.in_play = [card]
    if name in {"Crypt", "Changeling"}:
        player.in_play.append(get_card("Silver"))
    if name == "Cage":
        player.discard = cards("Gold")
        player.gained_cards_this_turn = ["Gold"]
    return state, player, opponent, card


def score(name):
    player = PlayerState(AuditPlayer())
    player.deck = cards(
        *(["Silver"] * 6),
        *(["Village"] * 6),
        *(["Duchy"] * 3),
        "Estate",
        "Province",
        "Small Castle",
        "Humble Castle",
        name,
    )
    if name == "Demesne":
        player.hand = cards("Gold", "Gold")
    if name == "Distant Lands":
        player.tavern_mat.append(player.deck.pop())
        return player.tavern_mat[0].get_victory_points(player)
    return player.deck[-1].get_victory_points(player)


def gains(names):
    from dominion.cards.plunder.loot_cards import LOOT_CARD_NAMES
    from dominion.cards.dark_ages.ruins import RUIN_VARIANT_NAMES

    return ", ".join(
        "Loot" if n in LOOT_CARD_NAMES else "Ruins" if n in RUIN_VARIANT_NAMES else n
        for n in names
    )


def play(name, types):
    state, player, other, card = setup(name, types)
    if name == "Ruins":
        return {"pile": len(state.pile_order["Ruins"])}
    if name == "Hovel":
        player.in_play.remove(card)
        player.hand.append(card)
        player.coins = 2
        state.phase = "buy"
        state._commit_buy(player, get_card("Estate"))
        return {"trashed": int(card in state.trash)}
    if name == "Temple":
        # Select Estate and Copper, then stop even if offered a third card.
        player.ai.choose_card_to_trash = lambda _, choices: next(
            (c for c in choices if c and c.name in {"Estate", "Copper"}), None
        )
    before = len(player.gained_cards_this_turn)
    card.on_play(state)
    fields = {
        "hand": len(player.hand) - 4,
        "actions": player.actions,
        "buys": player.buys - 1,
        "coins": player.coins,
        "coffers": player.coin_tokens,
        "debt": player.debt,
        "potions": player.potions,
        "vp": player.vp_tokens,
        "favors": player.favors,
        "villagers": player.villagers,
        "trash": len(state.trash),
        "exile": len(player.exile),
        "opponent_hand": len(other.hand) - 5,
        "opponent_exile": len(other.exile),
        "gain": gains(player.gained_cards_this_turn[before:]),
        "opponent_gain": gains(other.gained_cards_this_turn),
    }
    if name in {
        "Doctor",
        "Herald",
        "Bustling Village",
        "Sea Chart",
        "Envoy",
        "Vassal",
        "Scavenger",
        "Sage",
        "Bureaucrat",
        "Supplies",
        "Graverobber",
        "Develop",
    }:
        fields["deck_size"] = len(player.deck)
    if name in {
        "Princess",
        "Renown",
        "Bridge",
        "Bridge Troll",
        "Highway",
        "Inventor",
        "Quarry",
    }:
        fields["smithy_price"] = state.get_card_cost(player, get_card("Smithy"))
    if name == "Survivors":
        fields["discarded"] = len(player.discard)
    if name == "Outpost":
        fields["extra_turn"] = int(player.outpost_pending)
    if name == "Miser":
        fields["owned_coppers"] = player.count_in_deck("Copper")
    if name == "Paddock":
        fields["horses_left"] = state.supply["Horse"]
    if name in {"Temple", "Farmers' Market", "Wild Hunt"}:
        fields["pile_vp"] = getattr(
            state,
            {
                "Temple": "temple_pile_tokens",
                "Wild Hunt": "wild_hunt_pile_tokens",
                "Farmers' Market": "farmers_market_pile_tokens",
            }[name],
        )
    if name in {"Cage", "Farmhands", "Siren", "Silver Mine", "Gondola", "Crypt"}:
        fields["pending"] = int(card in player.duration)
    if name == "Prince":
        fields["owned_villages"] = player.count_in_deck("Village")
    if name == "Footpad":
        extra, owner, _, _ = setup(name)
        owner.in_play = []
        extra.supply[name] = 10
        extra.gain_from_supply(owner, "Silver")
        fields["action_phase_draw"] = len(owner.hand) - 4
    if name == "Coven":
        extra, _, target, second = setup(name)
        extra.supply["Curse"] = 0
        target.exile = cards("Curse")
        second.on_play(extra)
        fields["curses_still_exiled"] = len(target.exile)
        fields["curses_discarded"] = len(target.discard)
    if name == "Cage":
        fields["discard_removed"] = 1 - len(player.discard)
    if "reserve" in types or name == "Miser":
        fields["tavern"] = len(player.tavern_mat)
    if "duration" in types:
        player.hand = cards(*(["Copper"] * 5))
        if name == "Rope":
            player.ai.choose_card_to_trash = lambda *_: None
        if name == "Mastermind":
            player.hand[0] = get_card("Village")
        player.actions, player.buys, player.coins = 1, 1, 0
        player.gained_cards_this_turn = []
        state.phase = "start"
        state.do_duration_phase()
        fields.update(
            next_hand=len(player.hand) - 5,
            next_actions=player.actions - 1,
            next_buys=player.buys - 1,
            next_coins=player.coins,
            next_gain=gains(player.gained_cards_this_turn),
        )
        if name == "Jewels":
            fields["bottom_deck"] = int(player.deck[0] is card)
        if name == "Crew":
            fields["topdecked"] = int(player.deck[-1] is card)
    return {key: value for key, value in fields.items() if value}


def trigger(name, event):
    """Exercise a gain and a trash separately from play, each in a fresh state."""
    state, player, other, card = setup(name)
    state.phase = "action"
    player.actions_this_turn = player.actions_played = 0
    player.in_play = cards("Copper", "Silver", "Gold")
    player.gained_cards_this_turn = []
    if name == "Port":
        state.supply["Port"] = 10
    if name == "Temple":
        state.temple_pile_tokens = 3
    if name == "Ferryman":
        state.ferryman_card_name = "Village"
        state.ferryman_pile_order = ["Village"]
    if name == "Fortune":
        player.in_play.append(get_card("Gladiator"))
    if name in {"Gondola", "Haunted Mirror"}:
        player.hand[0] = get_card("Village")
    if name == "Haunted Mirror":
        state.supply["Ghost"] = 6
        state.non_supply_pile_names.add("Ghost")
    if name == "Squire":
        state.supply["Witch"] = 10
    if name == "Flag Bearer":
        from dominion.artifacts import get_artifact

        state.artifacts["Flag"] = get_artifact("Flag")

    trash = len(state.trash)
    in_play = len(player.in_play)
    gaining = event == "gain"
    if gaining:
        state.gain_card(player, card)
    else:
        state.trash_card(player, card)
    values = {
        "hand": len(player.hand) - 4,
        "other_hand": len(other.hand) - 5,
        "deck": len(player.deck) - 18,
        "play": len(player.in_play) - in_play,
        "actions": player.actions,
        "buys": player.buys - 1,
        "coins": player.coins,
        "coffers": player.coin_tokens,
        "villagers": player.villagers,
        "favors": player.favors,
        "vp": player.vp_tokens,
        "exile": len(player.exile),
        "trash": len(state.trash) - trash - int(not gaining),
        "gains": gains(player.gained_cards_this_turn[int(gaining) :]),
        "opponent_gain": gains(other.gained_cards_this_turn),
    }
    if gaining and player.gained_cards_this_turn[:1] != [name]:
        values["missing_gain"] = 1
    if card not in (player.discard if gaining else state.trash):
        values["location"] = next(
            (
                zone
                for zone in ("hand", "in_play", "deck", "exile", "duration", "discard")
                if card in getattr(player, zone)
            ),
            "trash" if card in state.trash else "other",
        )
    if name == "Flag Bearer":
        values["flag"] = int(state.artifacts["Flag"].holder is player)
    return {f"on_{event}_{k}": v for k, v in values.items() if v}


def examples():
    rows = json.loads((DATA / "examples.json").read_text())
    names = [row["card"] for row in rows]
    if names != sorted(set(names)):
        raise ValueError("Expected unique, sorted card names")
    return rows


def observe(row):
    """Measure actual effects, including unrequested extra resources."""
    saved = random.getstate()
    try:
        random.seed(123)
        name = row["card"]
        card = get_card(name)
        measured = {} if row["scenario"] == "score" else play(name, row["types"])
        measured["points"] = score(name)
        if name != "Ruins":
            for event in ("gain", "trash"):
                random.seed(123)
                measured.update(trigger(name, event))
        return {
            "cost": [card.cost.coins, card.cost.potions, card.cost.debt],
            "types": sorted(t.value for t in card.types),
            "effects": measured,
        }
    finally:
        random.setstate(saved)


def differences(row):
    """Report each field separately so an existing failure cannot hide a new one."""
    actual = observe(row)
    result = {}
    for field in ("cost", "types"):
        if row[field] != actual[field]:
            result[field] = [row[field], actual[field]]
    expected, measured = row["expected"], actual["effects"]
    for key in sorted(set(expected) | set(measured)):
        zero = "" if key.endswith(("gain", "gains")) and "missing" not in key else 0
        if key.endswith("_location"):
            zero = "discard" if key.startswith("on_gain_") else "trash"
        pair = [expected.get(key, zero), measured.get(key, zero)]
        if pair[0] != pair[1]:
            result[key] = pair
    return result


def categories(diff):
    return {
        "cost": "cost" in diff,
        "types": "types" in diff,
        "effect": bool(diff.keys() - {"types", "cost"}),
    }


def summarize(rows, findings):
    counts = Counter(total=0, flagged=0, cost=0, types=0, effect=0)
    for row in rows:
        diff = findings[row["card"]]
        counts.update(total=1, flagged=bool(diff), **categories(diff))
    return counts


def describe(diff):
    def value(field, v):
        if field == "cost":
            return (
                f"${v[0]}"
                + (f" + {v[1]} Potion" if v[1] else "")
                + (f" + {v[2]} Debt" if v[2] else "")
            )
        if field == "types":
            return " / ".join(x.title() for x in v)
        return str(v) if v != "" else "none"

    return "<br>".join(
        f"{field.replace('_', ' ')} {value(field, expected)} → {value(field, actual)}"
        for field, (expected, actual) in diff.items()
    )


def render(rows, findings):
    notes = json.loads((DATA / "notes.json").read_text())
    references = json.loads((DATA / "references.json").read_text())
    counts = summarize(rows, findings)
    lines = [
        "# Dominion card rules audit results",
        "",
        "Generated by [the audit runner](../scripts/audit_card_rules.py) from "
        "[reviewed expectations](../scripts/data/card-rules/examples.json). "
        "See the [fixtures, sources and limitations](card-rules-audit.md).",
        "",
        (f"Of {counts['total']} cards, **{counts['flagged']} differ** on at least one check. "
         "One card can differ in multiple columns."
         if counts["flagged"] else
         f"All **{counts['total']} cards** match the selected checks. "
         "The examples cover specific game states and choices."),
        "",
        "| Expansion | Tested | Price | Types | Behavior | Distinct cards flagged |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for expansion in sorted({r["set"] for r in rows}) + ["All"]:
        group = [r for r in rows if expansion == "All" or r["set"] == expansion]
        c = summarize(group, findings)
        lines.append(
            f"| {expansion} | {c['total']} | {c['cost']} | {c['types']} | {c['effect']} | {c['flagged']} |"
        )
    if counts["flagged"]:
        lines += [
            "",
            "## Discrepancies",
            "",
            "Each arrow runs from the expected value to the simulator result. "
            "Hand, money, Actions, Buys and opponent hand are changes. "
            "Gains are recorded in resolution order. Next refers to the isolated start of the next turn. "
            "An on-gain or on-trash field is measured in a separate run. [See fixture definitions](card-rules-audit.md#reading-the-examples).",
            "",
            "| Card and implementation | Expansion | Expected → observed | Interpretation | Rules |",
            "| --- | --- | --- | --- | --- |",
        ]
    for row in rows:
        name = row["card"]
        diff = findings[name]
        if not diff:
            continue
        source = Path(inspect.getfile(type(get_card(name)))).resolve().relative_to(ROOT)
        note = notes.get(name, "")
        reference = f"[Source]({references[name]})" if name in references else ""
        lines.append(
            f"| [{name}](../{source}) | {row['set']} | {describe(diff)} | {note} | {reference} |"
        )
    lines += [
        "",
        "## Cards matching the selected checks",
        "",
        "This list makes no claim about other interactions, timing windows or strategy quality.",
        "",
    ]
    for expansion in sorted({r["set"] for r in rows}):
        names = [
            r["card"] for r in rows if r["set"] == expansion and not findings[r["card"]]
        ]
        if names:
            lines += [f"### {expansion}", "", ", ".join(names), ""]
    return "\n".join(lines)


def leaderboard_overlap(results, findings):
    """Match declared names only. A reference does not establish a play or changed result."""
    flagged = {name for name, diff in findings.items() if diff}
    effects = {name for name in flagged if categories(findings[name])["effect"]}
    matches = {}
    for name, row in sorted(results.items()):
        names = flagged.intersection(row.get("cards", []))
        if names:
            matches[name] = {
                "behavior": sorted(names & effects),
                "price_or_type_only": sorted(names - effects),
            }
    return {
        "entries": len(results),
        "entries_with_flagged_cards": len(matches),
        "entries_with_behavior_differences": sum(
            bool(m["behavior"]) for m in matches.values()
        ),
        "declared_card_matches": matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--write-report", action="store_true", help="Refresh the observations only"
    )
    mode.add_argument(
        "--check", action="store_true", help="Check the reviewed report for drift"
    )
    mode.add_argument(
        "--leaderboard",
        type=Path,
        metavar="HTML",
        help="List saved strategies referencing flagged cards without changing the standings",
    )
    parser.add_argument(
        "--card", action="append", help="Run selected names, repeatable"
    )
    args = parser.parse_args()
    rows = examples()
    if args.card:
        if args.write_report or args.check or args.leaderboard:
            parser.error("Report operations require the full audit")
        missing = set(args.card) - {row["card"] for row in rows}
        if missing:
            parser.error(f"Outside the audit: {sorted(missing)}")
        rows = [row for row in rows if row["card"] in args.card]
    findings = {row["card"]: differences(row) for row in rows}
    if args.leaderboard:
        from dominion.reporting.tournament_state import read_snapshot

        snapshot = read_snapshot(args.leaderboard)
        if not snapshot:
            parser.error("No saved results at the specified path")
        print(json.dumps(leaderboard_overlap(snapshot["results"], findings), indent=2))
        return
    print(dict(summarize(rows, findings)))
    if args.write_report:
        OUTPUT.write_text(render(rows, findings))
    elif args.check:
        if OUTPUT.read_text() != render(rows, findings):
            raise SystemExit(
                "Results changed. Review the affected cards before regenerating the report."
            )
    else:
        for name, diff in findings.items():
            if diff or args.card:
                print(name, json.dumps(diff))
        if any(findings.values()):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
