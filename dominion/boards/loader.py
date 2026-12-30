"""Utilities for parsing Dominion board definition files."""

from dataclasses import dataclass, field
from pathlib import Path
import re


@dataclass(slots=True)
class BoardConfig:
    """Structured representation of a board definition."""

    kingdom_cards: list[str]
    events: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    ways: list[str] = field(default_factory=list)
    landmarks: list[str] = field(default_factory=list)
    allies: list[str] = field(default_factory=list)
    traits: dict[str, str] = field(default_factory=dict)  # {card_name: trait_name}
    # Rising Sun: pins the dealt Prophecy. Without this, any Omen board gets a
    # random Prophecy per game, which makes board evaluation non-stationary.
    prophecy: str | None = None
    # Optional setup rule for boards/scenarios where every card has a
    # permanent coin-cost discount. This is deliberately separate from
    # Flourishing Trade, whose additional unused-Actions-as-Buys rule would
    # otherwise change the scenario being simulated.
    card_cost_reduction: int = 0
    riverboat: str | None = None
    # Dark Ages: start with Necropolis, Hovel and Overgrown Estate, not Estates.
    shelters: bool = False


def _normalise_entry(entry: str) -> str:
    """Return a stripped entry or raise if empty."""

    value = entry.strip()
    if not value:
        raise ValueError("Board entry cannot be empty")
    return value


def _parse_trait_value(value: str) -> tuple[str, str]:
    """Return ``(trait_name, card_name)`` for supported Trait line formats."""

    match = re.fullmatch(r"(.+?)\s*\((.+)\)", value)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    match = re.fullmatch(r"(.+?)\s+-\s+(.+)", value)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    return "", ""


def _parse_landmark_value(value: str) -> str:
    """Return a normalized Landmark entry.

    Obelisk has a setup-time chosen pile. Board files can express that as
    ``Landmark: Obelisk (Temple)`` or ``Landmark: Obelisk - Temple``; the
    registry understands the parenthetical form.
    """

    landmark_name, chosen_pile = _parse_trait_value(value)
    if landmark_name and chosen_pile and landmark_name == "Obelisk":
        return f"{landmark_name} ({chosen_pile})"
    return value


def _parse_special_line(line: str, config: BoardConfig) -> bool:
    """Attempt to parse a special prefix line like ``Way: Foo``.

    Returns ``True`` when the line was handled.
    """

    prefix, _, remainder = line.partition(":")
    key = prefix.strip().lower()
    if not remainder:
        if key in {"card cost reduction", "cost reduction"}:
            raise ValueError(
                "Card cost reduction must be a non-negative integer, got ''"
            )
        return False

    value = _normalise_entry(remainder)

    if key == "event":
        config.events.append(value)
    elif key == "project":
        config.projects.append(value)
    elif key == "way":
        config.ways.append(value)
    elif key.startswith("way of the"):
        # ``Way of the Mouse: Native Village`` becomes
        # ``Way of the Mouse (Native Village)`` so the registry's
        # parametric-Way regex resolves the target.
        config.ways.append(f"{prefix.strip()} ({value})")
    elif key == "landmark":
        config.landmarks.append(_parse_landmark_value(value))
    elif key == "ally":
        config.allies.append(value)
    elif key == "riverboat":
        config.riverboat = value
    elif key == "prophecy":
        config.prophecy = value
    elif key == "shelters":
        if value.lower() not in {"yes", "no"}:
            raise ValueError(f"Shelters must be yes or no, got {value!r}")
        config.shelters = value.lower() == "yes"
    elif key in {"card cost reduction", "cost reduction"}:
        try:
            reduction = int(value)
        except ValueError as exc:
            raise ValueError(
                f"Card cost reduction must be a non-negative integer, got {value!r}"
            ) from exc
        if reduction < 0:
            raise ValueError(
                f"Card cost reduction must be a non-negative integer, got {value!r}"
            )
        config.card_cost_reduction = reduction
    elif key == "trait":
        # Formats: "Trait: TraitName - CardName" or "Trait: TraitName (CardName)".
        trait_name, card_name = _parse_trait_value(value)
        if trait_name and card_name:
            config.traits[card_name] = trait_name
    else:
        return False

    return True


def load_board(path: Path | str) -> BoardConfig:
    """Parse a Dominion board text file into a :class:`BoardConfig`.

    Lines without a ``":"`` separator are treated as kingdom piles. Lines
    beginning with recognised prefixes (``Event:``, ``Project:``, ``Way:``,
    ``Landmark:``, ``Ally:``, ``Prophecy:``, ``Trait:``) populate the
    corresponding collections. ``Riverboat: Name`` pins its set-aside Action.
    ``Shelters: yes`` replaces the starting Estates with the three Shelters.
    ``Card cost reduction: N`` applies a permanent
    scenario-level discount to every card. Comments (``#``) and blank lines
    are ignored.
    """

    board_path = Path(path)
    if not board_path.exists():
        raise FileNotFoundError(f"Board file not found: {board_path}")

    kingdom_cards: list[str] = []
    config = BoardConfig(kingdom_cards)

    for raw_line in board_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if _parse_special_line(line, config):
            continue

        kingdom_cards.append(_normalise_entry(line))

    if not kingdom_cards:
        raise ValueError(f"Board file {board_path} does not list any kingdom cards")

    if config.riverboat:
        from dominion.cards.registry import get_card
        from dominion.cards.base_card import CardCost

        target = get_card(config.riverboat)
        if ("Riverboat" not in kingdom_cards or target.name in kingdom_cards
                or not target.is_action or target.is_duration or target.cost != CardCost(5)):
            raise ValueError("Riverboat needs a separate non-Duration Action costing exactly $5")

    return config
