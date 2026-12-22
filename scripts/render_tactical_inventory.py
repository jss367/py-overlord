"""Render one evidence inventory covering every canonical registered card.

Reviewed entries are deliberately scoped by decision. A card's other effects
and every absent entry remain unreviewed, even if unrelated tests exist.
"""

from collections import Counter
from dataclasses import dataclass
import inspect
from pathlib import Path

from dominion.cards.registry import CARD_TYPES
from dominion.reporting.strategy_pages import card_expansion

OUTPUT = Path("docs/card-tactical-inventory.md")


@dataclass(frozen=True)
class Audit:
    decision: str
    rules: str
    wiring: str
    tactical: str
    hooks: tuple[str, ...]
    evidence: tuple[str, ...]
    followups: tuple[int, ...] = ()
    adapter: str = "dominion/ai/genetic_ai.py"


def reviewed_decisions():
    audits = {}

    def add(names, decision, hooks, tests, *, rules="Targeted regression audit; other interactions unreviewed",
            wiring="Connected/tested", tactical="Unreviewed", evidence=(), followups=(),
            adapter="dominion/ai/genetic_ai.py"):
        for name in names:
            audits[name] = Audit(decision, rules, wiring, tactical, tuple(hooks),
                                 tuple(tests) + tuple(evidence), tuple(followups), adapter)

    add(("Overlord", "Captain", "Band of Misfits"), "Supply Action target",
        ("choose_overlord_target", "choose_captain_target", "choose_band_of_misfits_target"),
        ("tests/test_shared_card_tactics.py", "tests/test_command_supply_rules.py"),
        rules="Scoped menus, virtual ownership, indirect plays, replay/Duration scheduling audit",
        tactical="Evaluated: fixed non-Duration panel; refreshed after rules fixes",
        evidence=("scripts/data/supply_action_evaluation.json", "scripts/data/supply_action_rules_validation.json",
                  "reports/strategies/supply-action-selection-evaluation.html"),
        followups=(390, 395, 396, 397, 405))
    for name in ("Overlord", "Captain", "Band of Misfits"):
        a = audits[name]
        hook = "choose_" + name.lower().replace(" ", "_") + "_target"
        audits[name] = Audit(a.decision, a.rules, a.wiring, a.tactical, (hook,), a.evidence, a.followups)

    add(("Workshop", "Remodel", "Anvil", "Quartermaster"), "Free gain / sacrifice / storage",
        ("choose_free_gain",), ("tests/test_free_gain_tactics.py", "tests/test_free_gain_evaluation.py"),
        tactical="Evaluated: mixed/regressing fixed panels",
        evidence=("scripts/data/free_gain_tactics_evaluation-2026-10-08-anvil-adapter.json",
                  "reports/strategies/free-gains-and-quartermaster-policy-evaluation.html"), followups=(391,))
    specific = {"Remodel": ("choose_remodel_option",),
                "Anvil": ("choose_anvil_option", "choose_anvil_gain", "choose_anvil_treasure_to_discard"),
                "Quartermaster": ("choose_quartermaster_option", "choose_quartermaster_gain", "quartermaster_take_all")}
    for name, hooks in specific.items():
        a = audits[name]
        audits[name] = Audit(a.decision, a.rules, a.wiring, a.tactical, a.hooks + hooks, a.evidence, a.followups)

    add(("Chapel", "Junk Dealer"), "Optional bounded / mandatory trash",
        ("choose_card_to_trash",), ("tests/test_set_aside_tactics.py",),
        tactical="Needs context: scenario coverage; strength not isolated", followups=(392,))
    a = audits["Junk Dealer"]
    audits["Junk Dealer"] = Audit(a.decision, a.rules, a.wiring, a.tactical,
                                ("choose_card_to_trash_with_junk_dealer",), a.evidence, a.followups)
    for name, hook in (("Gear", "choose_gear_set_aside"), ("Haven", "choose_card_to_set_aside_for_haven")):
        add((name,), "Next-turn set-aside", (hook,), ("tests/test_set_aside_tactics.py",),
            tactical="Evaluated: fixed kingdom; engine score regressions",
            evidence=("reports/strategies/trashing-discard-and-next-turn-card-decisions.html",), followups=(392, 398))
    add(("Courier",), "Optional Action/Treasure play from discard", ("choose_courier_target",),
        ("tests/test_courier.py",), followups=(348,))
    reaction_evidence = (
        "scripts/data/reaction_duration_tactics_evaluation.json",
        "scripts/data/reaction_duration_selective_response_evaluation.json",
        "scripts/data/gain-effect-ordering-reaction-validation.json",
        "reports/strategies/gain-effect-ordering-and-searchable-card-policies.html",
        "reports/strategies/barge-sleigh-and-torturer-policy-evaluation.html",
    )
    for name, hook in (("Barge", "should_resolve_barge_now"), ("Sleigh", "choose_sleigh_reaction")):
        add((name,), "Timing / gain destination", (hook,),
            ("tests/test_reaction_duration_tactics.py", "tests/test_menagerie_cards.py", "tests/test_gain_effect_ordering.py"),
            rules="Scoped owner-ordered gains, replay and original-destination tracking audit",
            tactical="Evaluated: fixed-policy and registered-board contrasts rerun on owner-ordered gain engine",
            evidence=reaction_evidence, followups=(410,))
    add(("Torturer",), "Attack mode and discards", ("choose_torturer_attack", "choose_cards_to_discard"),
        ("tests/test_reaction_duration_tactics.py", "tests/test_groundskeeper_margrave.py"),
        rules="Scoped choices, physical discards, gain reactions and attack order audit",
        tactical="Evaluated: fixed-policy and registered-board contrasts rerun on owner-ordered gain engine",
        evidence=reaction_evidence, followups=(410,))

    for name, hooks in (
        ("Watchtower", ("choose_watchtower_reaction",)),
        ("Clerk", ("choose_card_to_topdeck_for_clerk", "should_play_clerk_reaction")),
        ("Investment", ("choose_investment_mode", "choose_card_to_trash")),
        ("Bounty Hunter", ("choose_card_to_exile_for_bounty_hunter",)),
    ):
        add((name,), "Gain reaction" if name == "Watchtower" else "Attack response / start-turn reaction" if name == "Clerk"
            else "Mandatory hand trash / self-trash mode" if name == "Investment" else "Exile target / first-name bonus",
            hooks, ("tests/test_card_tactics_evaluation.py", "tests/test_genetic_ai_hooks.py",
                    "tests/test_searchable_card_policies.py",
                    "tests/test_menagerie_cards.py" if name == "Bounty Hunter" else "tests/test_prosperity_cards.py"),
            tactical="Evaluated: bounded mutation screen and fresh fixed-purchase validation; no improvement established",
            evidence=("scripts/data/card_tactics_screen.json", "scripts/data/card_tactics_validation.json",
                      "reports/strategies/card-reactions-investment-and-exile-evaluation.html",
                      "scripts/data/contextual-policy-search-screen.json",
                      "scripts/data/contextual-policy-search-validation.json",
                      "scripts/data/investment-accounting-validation.json",
                      "reports/strategies/gain-effect-ordering-and-searchable-card-policies.html"),
            followups=(394, 411, 413) if name == "Investment" else (394, 413))

    extra = (
        ("Knights", "Shared victim trash; each member's extras unreviewed", ("choose_card_to_trash_for_knight_attack",)),
        ("Rogue", "Victim trash; trash-pile gain policy unreviewed", ("choose_card_to_trash_for_rogue_attack",)),
        ("Stables", "Optional Treasure discard", ("choose_treasure_to_discard_for_stables",)),
        ("Spice Merchant", "Optional Treasure trash and mode", ("choose_treasure_to_trash_for_spice_merchant", "choose_spice_merchant_mode")),
        ("Armory", "Mandatory deck gain", ("choose_armory_gain",)),
        ("Artificer", "Discard budget / deck gain", ("choose_artificer_gain", "choose_cards_to_discard")),
        ("Scheme", "Clean-up topdeck", ("choose_card_to_topdeck_for_scheme",)),
    )
    for name, decision, hooks in extra:
        add((name,), decision, hooks, ("tests/test_kolkata_board_cards.py",), followups=(394,))
    # The ten member entries are scoped to the shared victim decision only.
    from dominion.cards.dark_ages.knights import KNIGHT_NAMES
    for name in KNIGHT_NAMES:
        audits[name] = audits["Knights"]

    add(("Ironworks",), "Contextual mandatory free gain and live-type bonuses", ("choose_free_gain",),
        ("tests/test_ironworks_engineer_context.py", "tests/test_suzhou_board_rules.py",
         "scripts/data/ironworks-engineer-validation.json",
         "reports/strategies/ironworks-and-engineer-contextual-gain-evaluation.html"),
        rules="Scoped costs / exposed piles / live bonuses / gain reactions audited",
        tactical="Measured diagnostic alternative; inherited purchase policy retained")
    add(("Engineer",), "Contextual sequential gains and optional self-trash",
        ("choose_free_gain", "should_trash_engineer_for_extra_gains"),
        ("tests/test_ironworks_engineer_context.py", "tests/test_recruiter_kitsune_rules.py",
         "scripts/data/ironworks-engineer-validation.json",
         "scripts/data/ironworks-engineer-registered-validation.json"),
        rules="Scoped costs / exposed piles / conditional self-trash / reactions audited",
        tactical="Measured joint-gain diagnostic; conservative keep policy retained", adapter="dominion/ai/base_ai.py")
    add(("Counterfeit",), "Optional Treasure replay/trash", ("should_replay_treasure_with_counterfeit",),
        ("tests/test_recruiter_kitsune_rules.py",), adapter="dominion/ai/base_ai.py")
    add(("Moneylender",), "Optional Copper trash", ("should_trash_copper_for_moneylender",),
        ("tests/test_groundskeeper_margrave.py",))
    add(("Minion",), "Money vs redraw", ("choose_minion_mode",), ("tests/test_three_unused_kingdoms.py",))
    add(("Courtier",), "Reveal and bonus combination", ("choose_courtier_reveal", "choose_courtier_options"),
        ("tests/test_three_unused_kingdoms.py",), followups=(344, 421))

    named = ("Courtier", "Courier", "Knights", "Rogue", "Stables", "Spice Merchant",
             "Armory", "Artificer", "Scheme", "Chapel", "Junk Dealer", "Counterfeit",
             "Moneylender", "Minion", *KNIGHT_NAMES)
    additional_hooks = {
        "Rogue": ("should_gain_from_trash_with_rogue",),
        "Artificer": ("choose_artificer_discards", "choose_artificer_gain_after_discard"),
    }
    rule_issues = {"Courtier": (421, 427, 429), "Rogue": (422, 430), "Knights": (423,),
                   "Artificer": (424,), "Stables": (425, 429), "Spice Merchant": (425, 429),
                   "Counterfeit": (426, 429)}
    for name in named:
        audit = audits[name]
        audits[name] = Audit(
            "Victim trash and mandatory trash-pile gain" if name == "Rogue" else audit.decision,
            "Scoped physical choices / timing / live types audited; current Inheritance and printed Capitalism classification covered separately (#427, #429)",
            "Connected/tested",
            "Evaluated: fixed-priority diagnostic screen and fresh validation; no replacement established; saved study predates review-only rule follow-ups",
            audit.hooks + additional_hooks.get(name, ()),
            audit.evidence + (
                "tests/test_named_card_decisions.py", "tests/test_named_card_evaluation.py",
                "scripts/data/named-card-decisions-screen.json",
                "scripts/data/named-card-decisions-validation.json",
                "scripts/data/named-card-registered-before.json",
                "scripts/data/named-card-registered-after.json",
                "reports/strategies/remaining-named-card-decisions-and-rules.html"),
            tuple(dict.fromkeys(audit.followups + rule_issues.get(name, (423,) if name in KNIGHT_NAMES else ()))),
            audit.adapter,
        )
    add(("Trader",), "Optional owner-ordered post-gain exchange",
        ("should_reveal_trader", "choose_gain_effect"),
        ("tests/test_named_card_decisions.py", "tests/test_trader.py",
         "tests/test_trash_gain_supply.py", "tests/test_gain_from_supply.py",
         "tests/test_gain_source_destinations.py"),
        rules="Scoped original gain identity / ordering / stop-moving / ordinary, ordered and present non-Supply pile returns",
        tactical="Unreviewed: baseline declines; reaction forwarding and rules tested, no isolated preference comparison",
        evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",), followups=(430,))
    add(("Groom",), "Original live-type follow-up bonuses / Horse setup", ("choose_buy",),
        ("tests/test_named_card_decisions.py", "tests/test_menagerie_cards.py"),
        rules="Scoped original-gain type snapshot, printed Victory draw/Action and non-Supply Horse setup; general menus/costs unreviewed",
        tactical="Unreviewed: purchase-priority adapter tested; no isolated preference comparison",
        evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",), followups=(431,))
    add(("Blockade",), "Per-play storage / independent watches / one-shot returns", (),
        ("tests/test_named_card_decisions.py", "tests/test_command_supply_rules.py",
         "tests/test_gain_effect_ordering.py", "tests/test_gain_source_destinations.py",
         "tests/test_seaside_cards.py", "tests/test_blockade_replays.py"),
        rules="Scoped initial storage / printed placement / gain movement / failed replay / own-turn / virtual-play / repeated storage / per-play immunity / active-duration ownership / source transfer / per-player returns / multiplier return audit; general menus and tactical choices unreviewed",
        wiring="Automatic watcher tested; gain-choice strategy forwarding unreviewed",
        tactical="Unreviewed: no isolated preference comparison",
        evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",),
        followups=(432, 433, 434, 436, 438), adapter="dominion/cards/seaside/blockade.py")
    add(("Nomad Camp", "Ghost Town", "Guardian", "Night Watchman", "Den of Sin"),
        "Printed initial gain destination / explicit source precedence", (),
        ("tests/test_named_card_decisions.py", "tests/test_gain_source_destinations.py"),
        rules="Scoped initial placement / reactions / source override audit; play abilities and other interactions unreviewed",
        wiring="Automatic initial placement tested; play-choice forwarding unreviewed",
        tactical="Unreviewed: no isolated preference comparison",
        evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",),
        followups=(434, 435), adapter="dominion/game/game_state.py")
    add(("Forge",), "Selected gain enters shared placement/reaction event", (),
        ("tests/test_named_card_decisions.py",),
        rules="Scoped gain-path placement / reactions / counters / conservation audit; trash and cost menus unreviewed",
        wiring="Shared gain event tested; strategy choice forwarding unreviewed",
        tactical="Unreviewed: no isolated preference comparison",
        evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",),
        followups=(435,), adapter="dominion/cards/prosperity/forge.py")
    for name, adapter in (("Trail", "dominion/cards/hinterlands/trail.py"),
                          ("Berserker", "dominion/cards/hinterlands/berserker.py"),
                          ("Buried Treasure", "dominion/cards/plunder/kingdom_cards.py")):
        add((name,), "On-gain self-play from initial owned storage", (),
            ("tests/test_named_card_decisions.py", "tests/test_gain_effect_ordering.py"),
            rules="Scoped initial-storage self-play / prior-movement stop / conservation audit; other instructions and choices unreviewed",
            wiring="Shared indirect-play path tested; strategy choices unreviewed",
            tactical="Unreviewed: no isolated preference comparison",
            evidence=("reports/strategies/remaining-named-card-decisions-and-rules.html",),
            followups=(436,), adapter=adapter)
    for name, hooks in (
        ("Archive", ("choose_archive_card",)),
        ("Cargo Ship", ("should_set_aside_cargo_ship",)),
        ("Church", ("choose_cards_to_set_aside_for_church", "choose_church_trash")),
    ):
        add((name,), "Repeated physical source storage and next-turn instructions", hooks,
            ("tests/test_inheritance_reserve_duration.py",),
            rules="Scoped Inheritance / replay storage / return / ownership audit; other interactions unreviewed",
            wiring="Existing callbacks exercised through physical source plays",
            evidence=("reports/strategies/capitalism-and-inheritance-rules-and-policy-compatibility.html",),
            followups=(427,), adapter="dominion/ai/base_ai.py")
    for name, scope, hooks in (
        ("Patrol", "Terminal draw, reveal, Victory and Curse handling, topdeck order", ("order_cards_for_patrol",)),
        ("Patrician", "Shuffle to reveal and live cost threshold", ()),
        ("Emporium", "Printed bonuses, type, split pile size and VP tokens on gain", ()),
        ("Taskmaster", "Gain-time cost, activation order and duration cleanup", ()),
        ("Inn", "Draw, simultaneous discard and optional shuffle selection", ("choose_inn_actions",)),
        ("Colony", "Pile size, scoring and game end for two to four players", ()),
        ("Platinum", "Pile size, price and Treasure income", ()),
        ("Artisan", "Discounted gain to hand and topdeck", ("choose_card_to_topdeck_from_hand",)),
        ("Butcher", "Single replacement and Coffer accounting", ("choose_free_gain",)),
    ):
        test = "tests/test_butcher.py" if name == "Butcher" else "tests/test_leaderboard_rules.py"
        add((name,), scope, hooks, (test,),
            rules="Scoped printed rules and state transitions. See audit for exclusions.",
            wiring="Decision exercised" if hooks else "Fixed effect",
            evidence=("docs/simulator-audit.md",),
            adapter="dominion/ai/genetic_ai.py" if hooks else "dominion/game/game_state.py")
    return audits


def inventory():
    audits = reviewed_decisions()
    unknown = audits.keys() - CARD_TYPES.keys()
    if unknown:
        raise ValueError(f"Unregistered audited cards: {sorted(unknown)}")
    return [(name, card_expansion(name), audits.get(name))
            for name in sorted(CARD_TYPES, key=lambda n: (card_expansion(n), n))]


def link(path):
    return f"[`{path}`](../{path})"


def render():
    rows = inventory()
    counts = Counter(expansion for _, expansion, _ in rows)
    reviewed = Counter(expansion for _, expansion, audit in rows if audit)
    lines = ["# Card decision evidence inventory", "",
        "Generated from `scripts/render_tactical_inventory.py` and the canonical card registry.",
        "Run `PYTHONPATH=. python scripts/render_tactical_inventory.py` after adding cards or evidence.", "",
        "See the separate [544-card rules audit](card-rules-results.md) for prices, types and isolated "
        "effects. The decision reviews below track choices, engine wiring and tactical evaluation.", "",
        "This is the coverage source for [the shared-decision plan](card-tactical-defaults.md) and "
        "[parent #344](https://github.com/jss367/py-overlord/issues/344). Rules audits, engine wiring, "
        "and tactical evaluation are independent columns. Evaluated means measured on the declared panel, "
        "including losses; it does not certify strong play. Connected/tested does not imply evaluated. "
        "Needs forwarding and needs context remain open implementation work. Unreviewed means no claim "
        "in this audit, including for fixed-effect cards and their action order. Member cards and non-Supply "
        "cards are listed separately; counts are registered names, not kingdom piles.", "",
        "Merged decision work: [#404](https://github.com/jss367/py-overlord/pull/404) (supply targets), "
        "[#403](https://github.com/jss367/py-overlord/pull/403) (free gains), "
        "[#402](https://github.com/jss367/py-overlord/pull/402) (trash/discard/storage), "
        "[#348](https://github.com/jss367/py-overlord/pull/348) (Courier). "
        "Source inspection is limited to the named hooks and linked tests.", "",
        "## Coverage by expansion", "", "| Expansion | Registered names | Scoped reviewed entries | Unreviewed entries |",
        "| --- | ---: | ---: | ---: |"]
    for expansion in sorted(counts):
        lines.append(f"| {expansion} | {counts[expansion]} | {reviewed[expansion]} | {counts[expansion] - reviewed[expansion]} |")
    lines += ["", f"Total: {len(rows)} registered names; {sum(reviewed.values())} scoped entries; "
              f"{len(rows) - sum(reviewed.values())} unreviewed.", "",
              "Priority: finish active kingdoms and #393 timing/response coverage, then review Base, "
              "Prosperity, Menagerie and the remaining expansions. Ironworks and Engineer have contextual "
              "gain coverage; this does not certify their other card interactions.", "",
              "## Scoped evidence", "",
              "| Card | Expansion | Decision | Rules audit | Engine → AI wiring | Tactical evaluation | Evidence / follow-ups |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, expansion, audit in rows:
        if not audit:
            continue
        hooks = ", ".join(f"`{hook}`" for hook in audit.hooks)
        hook_path = f" → {hooks}" if hooks else ""
        evidence = "; ".join(link(p) for p in audit.evidence)
        engine = Path(inspect.getfile(CARD_TYPES[name])).resolve().relative_to(Path.cwd())
        evidence = link(str(engine)) + "; " + evidence
        issues = ", ".join(f"[#{n}](https://github.com/jss367/py-overlord/issues/{n})" for n in audit.followups)
        lines.append(f"| {name} | {expansion} | {audit.decision} | {audit.rules} | "
                     f"{audit.wiring}: {link(audit.adapter)}{hook_path} | {audit.tactical} | {evidence}; {issues} |")
    lines += ["", "## Cards without a decision review", "",
              "This inventory leaves decision rules, wiring and tactical quality open for these cards. "
              "A source link identifies the implementation to audit, not evidence of correctness.", "",
              "| Card | Expansion | Decision | Rules | Wiring | Tactics | Source |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    root = Path.cwd()
    for name, expansion, audit in rows:
        if audit:
            continue
        source = Path(inspect.getfile(CARD_TYPES[name])).resolve().relative_to(root)
        lines.append(f"| {name} | {expansion} | Unreviewed | Unreviewed | Unreviewed | Unreviewed | {link(str(source))} |")
    lines += ["", "## Shared gain-source destination checks", "",
        "`tests/test_gain_source_destinations.py` separately checks initial placement, "
        "Watchtower trash/topdeck reactions and legal Changeling exchanges through 24 source callbacks. "
        "Hand/deck gains declare their destination before reactions; independent storage/play "
        "instructions keep the actual observed gain and respect movement tracking. This is scoped "
        "shared-pipeline rules coverage, not a complete audit of these cards' internal choices, "
        "other effects or tactical policies. The decision-family statuses above remain scoped "
        "to their stated audits; the current HTML gain-ordering guide records this distinction.", ""]
    lines += ["", "## Optimizer coverage is separate", "",
        "`card_decision_policies` exposes validated finite Watchtower, Clerk, Investment, "
        "Bounty Hunter and gain-order settings through structured genomes, native mutation, "
        "crossover and Python export/discovery. None, empty mappings and explicit settings "
        "remain distinct; custom callables and explicit priority rules keep precedence. "
        "Existing supply, free-gain and trash lists remain independent. The linked new study "
        "records each genotype and actual varied fields, then validates its locked selection "
        "on fresh seeds with fixed purchases. This bounded screen is not a joint search of "
        "all purchase, storage and tactical decisions; arbitrary Python hooks are not genes.", "",
        "Baseline-change rule: freeze the candidate and purchases before fresh seat-balanced validation, "
        "record decision firings and raw seed outcomes, and reevaluate every affected registered strategy "
        "on its own board before changing production defaults. The current Investment accounting fix preserves ordinary-hand choices; optional search settings do not change other shared defaults. "
        "Existing supply, free-gain and storage studies contain their own strategy reevaluations. "
        "Historical standings remain historical evidence.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    OUTPUT.write_text(render())
