import importlib
import importlib.util
import inspect
import logging
from pathlib import Path
import sys
from typing import Callable, Dict, Optional

from dominion.strategy.enhanced_strategy import EnhancedStrategy


class StrategyLoader:
    """Handles loading and managing Dominion game strategies."""

    def __init__(self, strategies_dir: Optional[str] = None):
        if strategies_dir is None:
            self.strategies_dir = Path(__file__).parent / "strategies"
        else:
            self.strategies_dir = Path(strategies_dir)
        self.strategies: Dict[str, Callable[[], EnhancedStrategy]] = {}
        # Track the *display* names we want to show to users (spaces, title-case)
        self._display_names: set[str] = set()
        self._load_all_strategies()

    @staticmethod
    def _slugify(name: str) -> str:
        """Return a CLI-friendly identifier for *name* (lowercase, no spaces)."""
        # Replace spaces and dashes with underscores then lowercase.
        return name.replace("-", " ").replace("_", " ").lower().replace(" ", "_")

    def _load_all_strategies(self) -> None:
        """Automatically load strategy factory functions from known directories."""
        directories = [(self.strategies_dir, "dominion.strategy.strategies")]

        # Generated strategies sit beside dominion in both a checkout and an
        # installed wheel. Never discover code from the caller's working directory.
        generated_dir = Path(__file__).resolve().parents[2] / "generated_strategies"
        if generated_dir.exists():
            self._bind_generated_package(generated_dir)
            directories.append((generated_dir, generated_dir.name))

        loaded_any = False
        for directory, module_prefix in directories:
            if not directory.exists():
                continue
            loaded_any = True
            self._load_from_directory(directory, module_prefix)

        if not loaded_any:
            logging.getLogger(__name__).warning("No strategy directories found; expected %s", self.strategies_dir)

    @staticmethod
    def _bind_generated_package(directory: Path) -> None:
        """Bind sibling imports to the shipped package before loading factories."""
        name = "generated_strategies"
        initializer = directory / "__init__.py"
        existing = sys.modules.get(name)
        if existing is not None:
            origin = getattr(existing, "__file__", None)
            if origin is None or Path(origin).resolve() != initializer.resolve():
                raise ImportError(f"{name} is already imported from {origin}; expected {initializer}")
            return

        spec = importlib.util.spec_from_file_location(
            name, initializer, submodule_search_locations=[str(directory)]
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load {name} from {initializer}")
        package = importlib.util.module_from_spec(spec)
        sys.modules[name] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            sys.modules.pop(name, None)
            raise

    def _load_from_directory(self, directory: Path, module_prefix: str) -> None:
        """Load strategies from *directory* using *module_prefix* for import names."""

        strategy_files = sorted(
            f for f in directory.glob("*.py") if f.stem != "__init__"
        )

        for file_path in strategy_files:
            try:
                # Import the module
                module_name = f"{module_prefix}.{file_path.stem}"
                if module_prefix == "generated_strategies":
                    # Reuse the same canonical modules as sibling imports and
                    # pickle, rather than executing a second copy of each class.
                    module = importlib.import_module(module_name)
                else:
                    spec = importlib.util.spec_from_file_location(module_name, file_path)
                    if spec is None or spec.loader is None:
                        continue

                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)

                # Look for strategy factory functions
                # These are functions that return EnhancedStrategy and start with 'create_'
                for name, obj in inspect.getmembers(module):
                    if (
                        inspect.isfunction(obj)
                        and name.startswith('create_')
                        and inspect.signature(obj).return_annotation == EnhancedStrategy
                    ):

                        # Clean up the strategy name
                        # Remove 'create_' prefix and convert to title case with spaces
                        strategy_name = name[7:].replace('_', ' ').title()
                        self.register_strategy(strategy_name, obj)
                        # Board tournaments label generated entrants by filename.
                        if module_prefix == "generated_strategies":
                            self.strategies.setdefault(file_path.stem, obj)

                        # Also register the strategy's internal name (strategy.name)
                        # as additional aliases so users can pass e.g. "TorturerEngine2".
                        try:
                            instance = obj()
                            internal_name = getattr(instance, 'name', '')
                        except Exception:
                            internal_name = ''

                        if internal_name:
                            # Register several alias forms for convenience
                            self.strategies.setdefault(internal_name, obj)
                            self.strategies.setdefault(internal_name.lower(), obj)
                            slug = self._slugify(internal_name)
                            mini_slug = slug.replace('_', '')
                            dash_slug = slug.replace('_', '-')
                            for alias in {slug, mini_slug, dash_slug}:
                                self.strategies.setdefault(alias, obj)

            except Exception as e:
                logging.getLogger(__name__).exception("Error loading strategy from %s: %s", file_path, e)

    def register_strategy(self, name: str, strategy_factory: Callable[[], EnhancedStrategy]) -> None:
        """Register a new strategy factory function.

        Besides the human-readable *name* (e.g. "Big Money") we also create
        alias keys that are easier to type on the command line (e.g.
        "big_money", "big-money", "bigmoney"). All aliases point to the same
        factory, so users can choose whichever they prefer.
        """
        # A replacement for the same display name must also replace its
        # existing aliases. Otherwise two spellings can run different players.
        previous = self.strategies.get(name)
        if previous is not None and previous is not strategy_factory and name in self._display_names:
            for alias, factory in self.strategies.items():
                if factory is previous and alias not in self._display_names:
                    self.strategies[alias] = strategy_factory
        # Primary display name (kept as provided)
        self.strategies[name] = strategy_factory
        self._display_names.add(name)

        # Generate and register aliases ---------------------------------
        slug = self._slugify(name)  # big_money
        mini_slug = slug.replace("_", "")  # bigmoney
        dash_slug = slug.replace("_", "-")  # big-money

        for alias in {slug, mini_slug, dash_slug, name.lower()}:
            # Do not overwrite an existing mapping if one is already present
            self.strategies.setdefault(alias, strategy_factory)

        # Log registration once per display name at debug level
        logging.getLogger(__name__).debug("Registered strategy: %s (aliases: %s)", name, ", ".join({slug, dash_slug}))

    def get_strategy_factory(
        self, name: str
    ) -> Optional[Callable[[], EnhancedStrategy]]:
        """Return the factory registered for ``name`` or one of its aliases."""
        # Try exact match first, then case-insensitive, then slugify attempt.
        strategy_factory = self.strategies.get(name)
        if strategy_factory is None:
            strategy_factory = self.strategies.get(name.lower())
        if strategy_factory is None:
            strategy_factory = self.strategies.get(self._slugify(name))
        return strategy_factory

    def get_strategy(self, name: str) -> Optional[EnhancedStrategy]:
        """Get a new instance of a strategy by name or any of its aliases."""
        strategy_factory = self.get_strategy_factory(name)
        if strategy_factory is None:
            return None
        return strategy_factory()

    def get_display_name(self, name: str) -> Optional[str]:
        """Return the registered display name for a strategy name or alias."""
        strategy_factory = self.strategies.get(name)
        if strategy_factory is None:
            strategy_factory = self.strategies.get(name.lower())
        if strategy_factory is None:
            strategy_factory = self.strategies.get(self._slugify(name))
        if strategy_factory is None:
            return None

        for display_name in self.list_strategies(include_retired=True):
            if self.strategies.get(display_name) is strategy_factory:
                return display_name
        return None

    def list_strategies(self, *, include_retired: bool = False) -> list[str]:
        """List active display names; explicit lookup also resolves retired factories."""
        return sorted(
            name for name in self._display_names
            if include_retired or not getattr(self.strategies[name], "retirement", None)
        )

    def list_retired_strategies(self) -> list[str]:
        """Return archived names for historical reports and opt-in evaluation."""
        return sorted(set(self.list_strategies(include_retired=True)) - set(self.list_strategies()))
