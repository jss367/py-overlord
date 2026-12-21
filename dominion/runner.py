import argparse
import importlib
import keyword
import logging
import random
import sys
from datetime import datetime
from pathlib import Path
from copy import deepcopy

import coloredlogs
import yaml

from dominion.boards.loader import BoardConfig, load_board
from dominion.analysis.strategy_library import find_compatible_strategies
from dominion.simulation.genetic_trainer import GeneticTrainer
from dominion.simulation.adversarial_league import genome_signature
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule, WayRule
from dominion.strategy.lint import cleanup_for_publication, lint_strategy
from dominion.strategy.condition_signature import condition_signature
from dominion.strategy.seed_policy import portable_condition

logger = logging.getLogger(__name__)
coloredlogs.install(level="INFO", logger=logger)


def load_kingdom_cards_from_yaml(yaml_path: str) -> tuple[list[str], dict]:
    """Load kingdom cards and optional training parameters from a YAML file."""
    try:
        with open(yaml_path, 'r', encoding="utf-8") as file:
            data = yaml.safe_load(file)
            if 'kingdom_cards' not in data:
                raise ValueError("YAML file must contain 'kingdom_cards' key")

            kingdom_cards = data['kingdom_cards']
            training_params = data.get('training_parameters', {})

            return kingdom_cards, training_params
    except FileNotFoundError:
        raise FileNotFoundError(f"YAML file not found: {yaml_path}")
    except yaml.YAMLError as e:
        raise ValueError(f"Error parsing YAML file: {e}")


def save_strategy_as_python(
    strategy: EnhancedStrategy,
    path: Path,
    class_name: str = "GeneratedStrategy",
    *,
    clean_for_publication: bool = True,
    board_config: BoardConfig | None = None,
    factory_name: str | None = None,
    description: str = "Auto-generated strategy from genetic training",
) -> EnhancedStrategy:
    """Save a Python module and return the player rebuilt from its exact source.

    A strategy evolved from a hand-written seed subclass keeps that class as
    its base (imported from the seed's module), so decision hooks the seed
    defines in code (multiplier targets, Steward mode, ...) survive export.
    """
    factory_name = factory_name or "create_" + class_name.lower()
    for name in (class_name, factory_name):
        if not name.isidentifier() or keyword.iskeyword(name):
            raise ValueError(f"Invalid Python identifier: {name!r}")
    seed_base = _importable_seed_base(strategy)
    multiplier_priority = list(getattr(strategy, "multiplier_priority", None) or [])
    if clean_for_publication:
        strategy = cleanup_for_publication(strategy, board_config=board_config)

    params = strategy.strategy_parameters()
    seed = None
    if params and seed_base is None:
        raise ValueError(f"Cannot export parameters without an importable seed for {strategy.name!r}")
    if seed_base is not None:
        module_name, seed_class = seed_base
        seed = getattr(importlib.import_module(module_name), seed_class)(**params)

    def condition_arg(name, rule):
        if rule.condition is None:
            return ""
        source = getattr(rule.condition, "_source", None)
        if portable_condition(source):
            return f", {source}"
        # The RHS is evaluated before replacing the entire list. Look up
        # closures by behavior, since evolution can reorder or remove rules.
        signature = condition_signature(rule.condition)
        for i, original in enumerate(getattr(seed, name, None) or []):
            if condition_signature(original.condition) == signature:
                return f", self.{name}[{i}].condition"
        raise ValueError(
            f"Cannot export condition for {name} rule {rule.card_name!r} "
            "without a portable rule builder or matching seed predicate"
        )

    def format_list(name: str, rules: list[PriorityRule | WayRule]) -> list[str]:
        if not rules:
            return [f"        self.{name} = []"]
        lines = [f"        self.{name} = ["]
        for rule in rules:
            builder = "PriorityRule"
            args = repr(rule.card_name)
            if name == "way_policy":
                builder = "WayRule"
                args += f", {rule.way_name!r}"
            lines.append(f"            {builder}({args}{condition_arg(name, rule)}),")
        lines.append("        ]")
        return lines

    needs_way_rule = bool(getattr(strategy, "way_policy", None))
    import_line = (
        "from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule, WayRule"
        if needs_way_rule
        else "from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule"
    )
    base_name = "EnhancedStrategy"
    lines = [import_line]
    if seed_base is not None:
        module_name, seed_class = seed_base
        base_name = "_SeedBase"
        lines.append(f"from {module_name} import {seed_class} as _SeedBase")
    lines += [
        "",
        "",
        f"class {class_name}({base_name}):",
        *(["    _parameter_seed = _SeedBase", ""] if params else []),
        "    def __init__(self) -> None:",
        f"        super().__init__(**{params!r})" if params else "        super().__init__()",
        f"        self.name = {strategy.name!r}",
        f"        self.description = {description!r}",
        "        self.version = \"1.0\"",
        "",
    ]

    # A seed base's __init__ fills these lists with the seed's own defaults,
    # so a seed-derived export must write every list, including ones that
    # evolved or were cleaned to empty; otherwise the seed's list would
    # silently come back when the module is loaded.
    always = seed_base is not None

    def emit(name: str, rules: list | None) -> None:
        if rules or always:
            lines.extend(format_list(name, list(rules or [])))
            lines.append("")

    emit("gain_priority", strategy.gain_priority)
    # None inherits purchase preferences; [] explicitly selects the tactical
    # baseline. Always write this nullable field, including seed overrides.
    free_gain = getattr(strategy, "free_gain_priority", None)
    if free_gain is None:
        lines.extend(["        self.free_gain_priority = None", ""])
    else:
        lines.extend(format_list("free_gain_priority", free_gain))
        lines.append("")
    from dominion.strategy.card_policies import validate_policies
    policies = validate_policies(getattr(strategy, "card_decision_policies", None))
    lines.extend([f"        self.card_decision_policies = {policies!r}", ""])
    emit("action_priority", strategy.action_priority)
    emit("captain_target_priority", getattr(strategy, "captain_target_priority", None))
    emit("band_of_misfits_target_priority", getattr(strategy, "band_of_misfits_target_priority", None))
    emit("treasure_priority", strategy.treasure_priority)
    emit("trash_priority", strategy.trash_priority)
    emit(
        "bounty_hunter_exile_priority",
        getattr(strategy, "bounty_hunter_exile_priority", None),
    )
    emit("discard_priority", getattr(strategy, "discard_priority", None))
    for attribute, default in (
        ("balanced_gain_source", None), ("balanced_gain_targets", []),
        ("protected_multipliers", []), ("landscapes", []),
    ):
        if hasattr(strategy, attribute):
            lines.append(f"        self.{attribute} = {getattr(strategy, attribute, default)!r}")
    lines.append("")
    emit("way_policy", getattr(strategy, "way_policy", None))
    emit("multiplier_priority", multiplier_priority)
    lines.extend([
        f"def {factory_name}() -> EnhancedStrategy:",
        f"    return {class_name}()",
    ])

    # Verify the exact generated module before overwriting a previous winner.
    source = "\n".join(lines) + "\n"
    namespace = {"__name__": "_export_check"}
    exec(compile(source, str(path), "exec"), namespace)
    restored = namespace[factory_name]()
    if genome_signature(restored) != genome_signature(strategy):
        raise ValueError(f"Export changed the decision policy for {strategy.name!r}")
    path.write_text(source, encoding="utf-8")
    return restored


def _importable_seed_base(strategy: EnhancedStrategy) -> tuple[str, str] | None:
    """Return ``(module, class)`` for the nearest class in ``strategy``'s
    lineage that is a hand-written seed a generated module can import, else
    None.

    The concrete class is not always importable itself: ``island_merge``
    loads champions under a throwaway ``champion_<stem>`` module name and the
    trainer deep-copies that class, so a merged winner descended from an
    island champion is ``champion_x.Champion(AlbuquerqueChapelBridgeEngine)``.
    Walking the MRO keeps the seed's coded hooks for such strategies instead
    of exporting them as plain ``EnhancedStrategy`` subclasses.
    """
    for cls in type(strategy).__mro__:
        if cls.__name__ in {"EnhancedStrategy", "BaseStrategy", "object"}:
            return None
        if "_parameter_seed" in vars(cls):
            continue
        module_name = cls.__module__
        if not module_name.startswith(("dominion.strategy.strategies", "generated_strategies")):
            continue
        if cls.__name__.startswith("_"):
            continue
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        # StrategyLoader executes seed modules from their file path without
        # registering them in sys.modules, so the class object here can differ
        # from the one a fresh import returns; match by name and lineage instead.
        exported = getattr(module, cls.__name__, None)
        if not isinstance(exported, type) or not issubclass(exported, EnhancedStrategy):
            continue
        if [c.__name__ for c in exported.__mro__] != [c.__name__ for c in cls.__mro__]:
            continue
        return module_name, cls.__name__
    return None


def merge_baseline_panel(base_panel: list, reused: list) -> list:
    """Return ``base_panel`` followed by the ``reused`` strategies not already
    present (dedup by name and policy signature; distinct policies retain
    unique display names without modifying callers' strategy objects).

    Pulled out of ``main()`` so the reuse-augments-default-baselines invariant
    is unit-testable without standing up an argparse/training run: with reuse on
    and no explicit baseline, the resolved panel must contain the default
    baselines (Big Money etc.) ALONGSIDE the reused strategies, never the reused
    strategies alone.
    """
    panel = list(base_panel)
    existing_names = {strategy.name for strategy in panel}
    existing = {(getattr(strategy, "_baseline_identity_name", strategy.name), genome_signature(strategy)) for strategy in panel}
    for strategy in reused:
        key = (getattr(strategy, "_baseline_identity_name", strategy.name), genome_signature(strategy))
        if key in existing:
            continue
        existing.add(key)
        if strategy.name in existing_names:
            strategy = deepcopy(strategy)
            original_name = strategy.name
            strategy._baseline_identity_name = key[0]
            suffix = 2
            while f"{original_name} ({suffix})" in existing_names:
                suffix += 1
            strategy.name = f"{original_name} ({suffix})"
        existing_names.add(strategy.name)
        panel.append(strategy)
    return panel


def main():
    # Set up argument parser
    parser = argparse.ArgumentParser(description="Train a Dominion strategy using genetic algorithms")
    parser.add_argument("--kingdom-cards", nargs="+", help="List of kingdom cards to use for training")
    parser.add_argument("--config", "-c", help="YAML configuration file containing kingdom cards")
    parser.add_argument(
        "--population-size", type=int, default=25, help="Population size for genetic algorithm (default: 25)"
    )
    parser.add_argument("--generations", type=int, default=40, help="Number of generations to run (default: 40)")
    parser.add_argument("--mutation-rate", type=float, default=0.1, help="Mutation rate (default: 0.1)")
    parser.add_argument(
        "--games-per-eval",
        type=int,
        default=None,
        help="Number of games to play per strategy evaluation (default: config value, else 30)",
    )
    parser.add_argument("--board", help="Board definition file containing kingdom cards and landscapes")
    parser.add_argument(
        "--confirm-min-games-per-opponent", type=int, default=100,
        help="Minimum confirmation games per opponent (default: 100; rounded up to seat pairs)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Worker processes for fitness evaluation (0 = one per CPU, 1 = run in-process)",
    )
    parser.add_argument(
        "--seed-strategy",
        help="Python module path to a strategy factory function to inject into the initial population "
        "(e.g. generated_strategies.torture_campaign_v2:create_torture_campaign_v2)",
    )
    parser.add_argument(
        "--seed-strategies",
        nargs="+",
        help="Additional module:function seed strategies to inject into the initial population.",
    )
    parser.add_argument(
        "--reuse-compatible-strategies",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Automatically reuse existing strategies whose referenced cards overlap this board. "
        "Selected strategies are injected as seeds and added to the baseline panel. "
        "On by default; disable with --no-reuse-compatible-strategies.",
    )
    parser.add_argument(
        "--trick-seeds",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Seed the population with trick-scanner-derived strategies when --board is given "
        "(one seed per surfaced mechanical interaction). On by default; disable with "
        "--no-trick-seeds.",
    )
    parser.add_argument(
        "--reuse-top-k",
        type=int,
        default=3,
        help="Maximum compatible strategies to reuse when --reuse-compatible-strategies is set (default: 3).",
    )
    parser.add_argument(
        "--reuse-min-overlap",
        type=int,
        default=2,
        help="Minimum non-base card overlap for automatic strategy reuse (default: 2).",
    )
    parser.add_argument(
        "--baseline-strategy",
        help="Python module path to a strategy factory function to evaluate against instead of Big Money "
        "(e.g. generated_strategies.torture_campaign_v2:create_torture_campaign_v2)",
    )
    parser.add_argument(
        "--baseline-panel",
        nargs="+",
        help="Multiple module:function specs evaluated as a panel of opponents. Games are split "
        "evenly across the panel; fitness is the mean per-opponent win rate. Overrides --baseline-strategy.",
    )

    args = parser.parse_args()

    # Determine kingdom cards from arguments, config file, or defaults
    kingdom_cards = None
    board_config: BoardConfig | None = None
    training_params = {}

    if args.board:
        try:
            board_config = load_board(args.board)
            kingdom_cards = board_config.kingdom_cards
            logger.info("Using board %s: %s", args.board, ", ".join(kingdom_cards))
            if board_config.ways:
                logger.info("  Ways: %s", ", ".join(board_config.ways))
            if board_config.projects:
                logger.info("  Projects: %s", ", ".join(board_config.projects))
            if board_config.events:
                logger.info("  Events: %s", ", ".join(board_config.events))
        except (FileNotFoundError, ValueError) as exc:
            logger.error("Error loading board: %s", exc)
            sys.exit(1)

    if args.kingdom_cards:
        kingdom_cards = args.kingdom_cards
        logger.info("Using kingdom cards from command line: %s", ", ".join(kingdom_cards))
        board_config = None
    elif args.config and not board_config:
        try:
            kingdom_cards, training_params = load_kingdom_cards_from_yaml(args.config)
            logger.info("Using kingdom cards from %s: %s", args.config, ", ".join(kingdom_cards))
            if training_params:
                logger.info("Loaded training parameters from config file")
        except (FileNotFoundError, ValueError) as e:
            logger.error("Error loading config file: %s", e)
            sys.exit(1)
    if kingdom_cards is None:
        # Default kingdom cards
        kingdom_cards = [
            "Village",
            "Smithy",
            "Market",
            "Festival",
            "Laboratory",
            "Mine",
            "Witch",
            "Moat",
            "Workshop",
            "Chapel",
        ]
        logger.info("Using default kingdom cards: %s", ", ".join(kingdom_cards))

    if board_config is None:
        board_config = BoardConfig(list(kingdom_cards))

    # Use parameters from command line args, falling back to YAML config, then defaults
    population_size = args.population_size or training_params.get('population_size', 5)
    generations = args.generations or training_params.get('generations', 10)
    mutation_rate = args.mutation_rate or training_params.get('mutation_rate', 0.1)
    # 10-game screens were pure noise (win-rate sd ~15pp); 30 is the floor at
    # which racing's refine/confirm stages can rescue the comparisons.
    games_per_eval = args.games_per_eval or training_params.get('games_per_eval', 30)

    # Create trainer with parameters
    trainer = GeneticTrainer(
        kingdom_cards=kingdom_cards,
        population_size=population_size,
        generations=generations,
        mutation_rate=mutation_rate,
        games_per_eval=games_per_eval,
        board_config=board_config,
        default_baseline_panel=True,
        workers=args.workers,
        confirm_min_games_per_opponent=args.confirm_min_games_per_opponent,
    )

    # Load strategies from module:function paths
    def _load_strategy(spec: str):
        module_path, func_name = spec.rsplit(":", 1)
        mod = importlib.import_module(module_path)
        return getattr(mod, func_name)()

    reusable_entries = []
    if args.reuse_compatible_strategies:
        try:
            reusable_entries = find_compatible_strategies(
                kingdom_cards,
                top_k=args.reuse_top_k,
                min_overlap=args.reuse_min_overlap,
            )
            if reusable_entries:
                logger.info(
                    "Reusable strategy seeds: %s",
                    ", ".join(
                        f"{entry.name} ({', '.join(sorted(entry.matched_cards))})"
                        for entry in reusable_entries
                    ),
                )
            else:
                logger.info("No reusable strategies met the compatibility threshold")
        except Exception as exc:
            # Reuse is a default-on enrichment, not a precondition — a broken
            # strategy file in the library must not kill the training run.
            logger.warning("Skipping strategy reuse — discovery failed: %s", exc)
            reusable_entries = []

    # Inject seed strategies if provided or discovered
    seed_specs = []
    if args.seed_strategy:
        seed_specs.append(args.seed_strategy)
    if args.seed_strategies:
        seed_specs.extend(args.seed_strategies)
    seed_specs.extend(entry.spec for entry in reusable_entries)

    seen_seed_specs: set[str] = set()
    for spec in seed_specs:
        if spec in seen_seed_specs:
            continue
        seen_seed_specs.add(spec)
        try:
            seed = _load_strategy(spec)
            trainer.inject_strategy(seed)
            logger.info("Injected seed strategy: %s", seed.name)
        except Exception as exc:
            logger.error("Failed to load seed strategy %s: %s", spec, exc)
            sys.exit(1)

    # Trick-scanner seeds: one strategy per mechanical interaction surfaced
    # on this board, so the GA starts with the trick encoded instead of
    # having to rediscover it by random mutation. Mirrors evolve.py.
    if args.trick_seeds and args.board and board_config is not None:
        from dominion.analysis.seed_genomes import build_seed_genomes

        try:
            trick_seeds = build_seed_genomes(board_config)
        except Exception as exc:
            logger.warning("Skipping trick seeds — scanner failed: %s", exc)
            trick_seeds = []
        if trick_seeds:
            trainer.inject_strategies([strategy for _, strategy in trick_seeds])
            logger.info(
                "Injected trick-scanner seeds: %s",
                ", ".join(name for name, _ in trick_seeds),
            )
        else:
            logger.info("Trick scanner surfaced no interactions for this board")

    # Establish the baseline panel BEFORE folding in reused strategies, so
    # reuse ADDS TO the panel instead of replacing it. Precedence for the base
    # panel: explicit --baseline-panel > explicit --baseline-strategy > the
    # trainer's default baseline panel (Big Money + compatible built-ins).
    panel: list = []
    if args.baseline_panel:
        try:
            panel = [_load_strategy(spec) for spec in args.baseline_panel]
            logger.info("Evaluating against panel: %s", ", ".join(p.name for p in panel))
        except Exception as exc:
            logger.error("Failed to load baseline panel: %s", exc)
            sys.exit(1)
    elif args.baseline_strategy:
        try:
            panel = [_load_strategy(args.baseline_strategy)]
            logger.info("Evaluating against baseline: %s", panel[0].name)
        except Exception as exc:
            logger.error("Failed to load baseline strategy: %s", exc)
            sys.exit(1)
    elif trainer.default_baseline_panel:
        panel = trainer.build_default_baseline_panel()
        if panel:
            logger.info("Using default baseline panel: %s", ", ".join(p.name for p in panel))

    if reusable_entries:
        reused_panel_specs = [
            entry.spec
            for entry in reusable_entries
            if entry.spec not in set(args.baseline_panel or [])
        ]
        try:
            reused_panel = [_load_strategy(spec) for spec in reused_panel_specs]
        except Exception as exc:
            logger.error("Failed to load reusable baseline strategy: %s", exc)
            sys.exit(1)
        # Dedup by name so a strategy that is both a default baseline and a
        # reuse entry is not doubled into the panel.
        before_names = {strategy.name for strategy in panel}
        panel = merge_baseline_panel(panel, reused_panel)
        added = [strategy for strategy in panel if strategy.name not in before_names]
        if added:
            logger.info(
                "Added reusable strategies to baseline panel: %s",
                ", ".join(strategy.name for strategy in added),
            )

    # Commit the assembled panel to the trainer. Mirror the historical
    # len(panel) > 1 split: a lone member becomes the single baseline.
    if len(panel) > 1:
        trainer.set_baseline_panel(panel)
    elif panel:
        trainer.set_baseline_strategy(panel[0])

    logger.info("Training parameters:")
    logger.info("  Population size: %d", population_size)
    logger.info("  Generations: %d", generations)
    logger.info("  Mutation rate: %s", mutation_rate)
    logger.info("  Games per evaluation: %d", games_per_eval)

    # Run training
    best_strategy, metrics = trainer.train()

    logger.info("Training complete!")
    logger.info("Final metrics: %s", metrics)

    if best_strategy is None:
        logger.info("No viable strategy was found.")
    else:
        best_strategy = cleanup_for_publication(best_strategy, board_config=board_config)
        lint_warnings = lint_strategy(best_strategy)
        if lint_warnings:
            logger.info("Strategy lint diagnostics:")
            for warning in lint_warnings[:10]:
                logger.info(
                    "  [%s] %s[%d] %s: %s",
                    warning.severity,
                    warning.list_name,
                    warning.index,
                    warning.card_name,
                    warning.message,
                )
            if len(lint_warnings) > 10:
                logger.info("  ... %d more diagnostics", len(lint_warnings) - 10)

        logger.info("Best strategy card priorities:")
        for rule in best_strategy.gain_priority:
            condition_str = f" (condition: {rule.condition})" if rule.condition else ""
            logger.info("  %s%s", rule.card_name, condition_str)

        # Validate the exported player. Training metrics describe the winner
        # before publication cleanup and are reported separately.
        strategies_dir = Path("generated_strategies")
        strategies_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        strategy_path = strategies_dir / f"strategy_{timestamp}.py"
        best_strategy = save_strategy_as_python(
            best_strategy, strategy_path, f"Strategy{timestamp}", clean_for_publication=False
        )
        logger.info("Saved strategy to %s", strategy_path)
        logger.info("Training win share: %.1f%%", metrics.get("win_rate", 0.0))

        if panel:
            from dominion.simulation.strategy_battle import StrategyBattle
            from dominion.ai.genetic_ai import GeneticAI
            from dominion.simulation.genetic_trainer import _distribute_games

            n_validation = 100
            # Keep both seats on the same shuffle seed, including for panels
            # whose size does not divide the validation budget evenly.
            pairs = _distribute_games(n_validation // 2, len(panel))
            games_for_opp = [2 * count for count in pairs]
            logger.info(
                "Validating: %d games distributed across %d-strategy panel (%s)...",
                sum(games_for_opp), len(panel), games_for_opp,
            )
            validation_battle = StrategyBattle(board_config=board_config, log_frequency=1000)
            validation_kingdom = board_config.kingdom_cards if board_config else kingdom_cards
            # List of (name, rate) so panel members sharing a name (e.g. two
            # BigMoneySmithy variants) each contribute independently to the mean.
            per_opp: list[tuple[str, float]] = []
            for idx, opp in enumerate(panel):
                games_per_opp = games_for_opp[idx]
                wins = 0
                for _ in range(pairs[idx]):
                    seed = random.getrandbits(31)
                    for first in (True, False):
                        ai = GeneticAI(deepcopy(best_strategy))
                        opponent = GeneticAI(deepcopy(opp))
                        seats = (ai, opponent) if first else (opponent, ai)
                        game = validation_battle._run_seeded_game(seed, *seats, validation_kingdom)
                        wins += game.win_share(ai)
                rate = wins / games_per_opp * 100
                per_opp.append((opp.name, rate))
                logger.info("  vs %s: %.1f%%", opp.name, rate)
            validation_battle.close()
            mean_rate = sum(r for _, r in per_opp) / len(per_opp)
            logger.info("Validation mean win share: %.1f%%", mean_rate)
            hardest, lowest = min(per_opp, key=lambda match: match[1])
            logger.info("Lowest win share: %.1f%% against %s", lowest, hardest)
            if mean_rate <= 50:
                logger.info("⚠️  Strategy did not beat panel mean (%.1f%%). Saved for inspection.", mean_rate)


if __name__ == "__main__":
    main()
