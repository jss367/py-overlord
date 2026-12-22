"""Index possible policy decisions across the tracked Python source.

Run from any directory. The TSV is a review queue, not a list of bugs.
The simulator may enforce an actual game rule, a branch may be a fallback,
and a hook can delegate through another method or a differently named policy.
"""

import argparse
import ast
from collections import Counter
import csv
from pathlib import Path
import subprocess
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
EFFECTS = {
    "cards",
    "events",
    "ways",
    "allies",
    "landmarks",
    "projects",
    "traits",
    "prophecies",
    "artifacts",
    "game",
    "boons.py",
    "hexes.py",
}
HOOK_PREFIXES = ("choose_", "should_", "name_card_", "order_", "use_", "quartermaster_")
RULES = {
    "projected_coins",
    "treasure_value_in_deck",
    "uncontested_piles",
    "pile_count",
    "provinces_left",
    "colonies_left",
    "max_in_deck",
    "multi_buy_greening",
    "can_buy_copies",
    "turn_number",
    "has_cards",
    "deck_count_diff",
    "deck_group_diff",
    "resources",
}


class Site(NamedTuple):
    kind: str
    location: str
    scope: str
    evidence: str
    implementation: str = ""


def sources():
    files = subprocess.check_output(["git", "ls-files", "-z", "*.py"], cwd=ROOT)
    for raw in sorted(files.decode().split("\0")):
        if not raw:
            continue
        path = Path(raw)
        if path.parts[0] != "tests" and path.name not in {
            Path(__file__).name,
            "probe_strategy_limits.py",
        }:
            yield path


def hook_index():
    """Resolve same-name methods by inheritance without executing a strategy."""
    hooks = {}
    for module, cls in (("base_ai", "AI"), ("genetic_ai", "GeneticAI")):
        path = Path("dominion/ai") / f"{module}.py"
        tree = ast.parse((ROOT / path).read_text())
        owner = next(
            n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls
        )
        for method in owner.body:
            if not isinstance(method, ast.FunctionDef) or not method.name.startswith(
                HOOK_PREFIXES
            ):
                continue
            # A reference to strategy includes named hooks and indirect policy
            # access. Its absence is a prompt to inspect further, not proof.
            mentions = any(
                (isinstance(n, ast.Attribute) and n.attr == "strategy")
                or (isinstance(n, ast.Constant) and n.value == "strategy")
                for n in ast.walk(method)
            )
            kind = "adapter" if cls == "GeneticAI" else "inherited"
            if mentions:
                kind += " with strategy reference"
            hooks[method.name] = (kind, f"{path}:{method.lineno}")
    return hooks


class Review(ast.NodeVisitor):
    def __init__(self, path, source, hooks):
        self.path = path
        self.effect = path.parts[0] == "dominion" and path.parts[1] in EFFECTS
        self.lines = source.splitlines()
        self.hooks = hooks
        self.scope = []
        self.rows = set()

    def record(self, node, kind, evidence="", implementation=""):
        self.rows.add(
            Site(
                kind,
                f"{self.path}:{node.lineno}",
                ".".join(self.scope),
                evidence or self.lines[node.lineno - 1].strip(),
                implementation,
            )
        )

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef

    def visit_Call(self, node):
        func = node.func
        name = getattr(func, "attr", getattr(func, "id", ""))
        if self.effect:
            hook = None
            if isinstance(func, ast.Attribute):
                hook = func.attr
            elif (
                name == "getattr"
                and len(node.args) > 1
                and isinstance(node.args[1], ast.Constant)
            ):
                hook = node.args[1].value
            if isinstance(hook, str) and hook.startswith(HOOK_PREFIXES):
                kind, implementation = self.hooks.get(hook, ("other hook", ""))
                if hook == "choose_buy" and self.scope[-1:] != ["_choose_safe_buy"]:
                    kind = "purchase hook outside buying"
                self.record(node, kind, hook, implementation)
            if name in {"min", "max", "sorted", "sort", "next", "choice", "sample"}:
                # Exclude plain bounds like min(2, len(hand)).
                if name not in {"min", "max"} or len(node.args) == 1 or node.keywords:
                    self.record(node, "effect selection")
        elif name in RULES:
            self.record(node, "strategy rule", ast.unparse(node))
        elif name in {
            "next",
            "islice",
            "sample",
            "min",
            "max",
            "sorted",
        } and self.path.parts[1:2] in {("analysis",), ("search.py",)}:
            self.record(node, "candidate selection")
        self.generic_visit(node)

    def visit_Subscript(self, node):
        if self.effect and (
            ast.unparse(node.slice) in {"0", "-1"}
            or isinstance(node.slice, ast.Slice)
            and node.slice.upper is not None
        ):
            self.record(node, "effect index")
        self.generic_visit(node)

    def visit_Compare(self, node):
        expr = ast.unparse(node)
        if any(
            word in expr.lower()
            for word in (
                "coin",
                "money",
                "cash",
                "treasure",
                "income",
                "coffer",
                "price",
                "cost",
                "province",
                "colony",
                "pile",
                "buys",
                "debt",
                "afford",
                "vp",
                "victory",
                "junk",
                "turn_number",
                "turns_taken",
                "actions",
                "draw",
                "terminal",
            )
        ):
            self.record(node, "resource comparison", expr)
        self.generic_visit(node)


def scan(path, source, hooks):
    review = Review(path, source, hooks)
    review.visit(ast.parse(source, filename=str(path)))
    return sorted(
        review.rows, key=lambda row: (int(row.location.rsplit(":", 1)[1]), row)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="Write the review queue as a TSV file."
    )
    args = parser.parse_args()
    hooks = hook_index()
    files = list(sources())
    rows = [
        row for path in files for row in scan(path, (ROOT / path).read_text(), hooks)
    ]
    print(
        f"Scanned {len(files)} Python files, including {sum(p.parts[:2] == ('dominion', 'cards') for p in files)} card modules."
    )
    for kind, count in sorted(Counter(row.kind for row in rows).items()):
        print(f"{count:5}  {kind}")
    if args.output:
        with args.output.open("w", newline="") as f:
            writer = csv.writer(f, delimiter="\t", lineterminator="\n")
            writer.writerow(Site._fields)
            writer.writerows(rows)


if __name__ == "__main__":
    main()
