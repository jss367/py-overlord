"""Boundaries between portable priority rules and hand-written seed behavior."""

import ast
from copy import deepcopy
from functools import lru_cache

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule


@lru_cache(maxsize=2048)
def portable_condition(source: str | None) -> bool:
    """Only emit calls to public rule builders with literal or nested arguments.

    A custom predicate may use an arbitrary identity string for _source.
    Such strings are fingerprints, not necessarily executable Python.
    """
    if not source:
        return False

    def valid_call(node):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "PriorityRule"
            and not node.func.attr.startswith("_")
            and isinstance(vars(PriorityRule).get(node.func.attr), staticmethod)
            and not node.keywords
        ):
            return False
        for arg in node.args:
            if isinstance(arg, ast.Call):
                if not valid_call(arg):
                    return False
            else:
                ast.literal_eval(arg)
        return True

    try:
        return valid_call(ast.parse(source, mode="eval").body)
    except (ValueError, SyntaxError):
        return False


def has_seed_conditions(strategy: EnhancedStrategy) -> bool:
    """Opaque predicates must stay with the constructor that created them."""
    return any(
        rule.condition is not None
        and not portable_condition(getattr(rule.condition, "_source", None))
        for name, rules in vars(strategy).items()
        if name.endswith("_priority") or name == "way_policy"
        for rule in rules or []
    )


@lru_cache(maxsize=256)
def decision_hooks(cls: type) -> tuple:
    """Identify custom implementations, ignoring wrappers that just set lists."""
    return tuple(
        (base.__module__, base.__qualname__)
        for base in cls.__mro__
        if base is not EnhancedStrategy
        and any(
            name.startswith(("choose_", "should_", "select_", "decide_"))
            or (name in vars(EnhancedStrategy) and not name.startswith("__") and callable(method))
            for name, method in vars(base).items()
        )
    )


def parameter_seed(strategy: EnhancedStrategy) -> type:
    """Rebuild derived state with the original constructor, even after export."""
    return getattr(strategy, "_parameter_seed", type(strategy))


def rebuild_parameter_seed(strategy: EnhancedStrategy, params: dict) -> EnhancedStrategy:
    """Keep an independent gain plan while rebuilding constructor-derived rules."""
    child = parameter_seed(strategy)(**params)
    if (child.free_gain_priority is None and strategy.free_gain_priority is not None
            and type(child).choose_free_gain is EnhancedStrategy.choose_free_gain):
        child.free_gain_priority = deepcopy(strategy.free_gain_priority)
    return child


def mutate_parameters(strategy: EnhancedStrategy, rate: float, rng) -> EnhancedStrategy:
    """Nudge live caps and thresholds, rebuilding any derived rules and caches."""
    if rate <= 0:
        return strategy
    params = deepcopy(strategy.strategy_parameters())
    edits = []
    for key, limit in strategy.parameter_limits.items():
        # Target policies store ordered [card, cap] pairs. Keep the cards
        # and their order intact, making each cap independently searchable.
        fields = [(pair, 1) for pair in params[key]] if key == "targets" else [(params, key)]
        for container, index in fields:
            value = container[index]
            if type(value) is int and 0 <= value <= limit:
                edits.append((container, index, limit))
    if not edits:
        return strategy
    selected = [edit for edit in edits if rng.random() < rate] or [rng.choice(edits)]
    for container, index, limit in selected:
        value = container[index]
        container[index] = rng.choice([n for n in (value - 1, value + 1) if 0 <= n <= limit])
    return rebuild_parameter_seed(strategy, params)
