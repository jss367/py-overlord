"""Conservation checks for closed fixtures with normal Supply piles.

Use physical zones rather than all_cards(), whose deduplication can hide a card
in two places. Duration queues contain instruction references; older cards may
also use them as the sole location of their physical source. Setup-only cards
and other global decks are outside these fixtures' inventory contract.
"""

from collections import Counter
from contextlib import contextmanager


def inventory(state):
    """Count Supply, owned zones, and trash; reject invalid physical locations."""
    return _snapshot(state)[0]


def _snapshot(state):
    """Also retain physical objects and named Supply counts for transitions."""
    for name, count in state.supply.items():
        assert count >= 0, f"negative Supply count: {name}={count}"
    counts = Counter({name: n for name, n in state.supply.items() if name not in state.pile_order})
    for pile, names in state.pile_order.items():
        assert state.supply[pile] == len(names), (
            f"pile accounting mismatch: {pile} has {state.supply[pile]} in Supply but {len(names)} ordered cards"
        )
        counts.update(names)
    supply = counts.copy()

    locations = {}
    cards = {}

    def add(card, location):
        assert not getattr(card, "virtual_supply_play", False), f"virtual card {card.name} in {location}"
        assert not getattr(card, "returned_to_supply", False), f"returned card {card.name} still in {location}"
        previous = locations.get(id(card))
        assert previous is None, f"{card.name} occupies multiple physical zones: {previous} and {location}"
        locations[id(card)] = location
        cards[id(card)] = (card, card.name)
        counts[card.name] += 1

    for index, player in enumerate(state.players):
        for zone_index, zone in enumerate(player._physical_card_zones()):
            for offset, card in enumerate(zone):
                add(card, f"player[{index}].physical_zone[{zone_index}][{offset}]")
    for index, card in enumerate(state.trash):
        add(card, f"trash[{index}]")

    # A transferred or trashed source can remain in its old owner's queue.
    # Its real location takes precedence over every pending reference.
    physical = set(locations)
    pending_owners = {}
    for index, player in enumerate(state.players):
        for card in player.duration + player.multiplied_durations + player._resolving_duration_sources:
            if id(card) in physical or getattr(card, "virtual_supply_play", False) or getattr(card, "returned_to_supply", False):
                continue
            previous = pending_owners.setdefault(id(card), index)
            assert previous == index, f"{card.name} has only pending references from multiple owners"
            if id(card) not in locations:
                add(card, f"player[{index}].duration_only")
    return +counts, cards, supply


class CardConservation:
    """Keep a baseline and annotate every failing transition with its seed."""

    def __init__(self, state, *, seed):
        if not __debug__:
            raise RuntimeError("Closed inventory checks require Python assertions. Run without -O.")
        self.seed = seed
        try:
            self.expected, self._cards, self._supply = _snapshot(state)
        except Exception as error:
            self._annotate(error, state, "initial inventory")
            raise

    def _annotate(self, error, state, step):
        context = (f"seed={self.seed}; step={step}; phase={state.phase}; "
                   f"turn={state.turn_number}; player={state.current_player_index}")
        if context not in getattr(error, "__notes__", []):
            error.add_note(context)

    def check(self, state, step, *, copy_memo=None):
        """Check totals and identities; explicitly rebind a deepcopy via its memo."""
        try:
            actual, cards, supply = _snapshot(state)
            assert actual == self.expected, (
                f"card inventory changed: missing={dict(self.expected - actual)}, "
                f"extra={dict(actual - self.expected)}"
            )
            if copy_memo is not None:
                assert supply == self._supply, "deepcopy changed Supply"
                assert all(key in copy_memo for key in self._cards), "deepcopy memo is missing physical cards"
                expected_cards = {id(copy_memo[key]): name for key, (_card, name) in self._cards.items()}
                assert {key: name for key, (_card, name) in cards.items()} == expected_cards, (
                    "deepcopy changed physical card identities"
                )
            else:
                returned = Counter()
                for key, (card, name) in self._cards.items():
                    if key in cards:
                        assert cards[key][1] == name, f"physical card changed name: {name} to {cards[key][1]}"
                    else:
                        assert getattr(card, "returned_to_supply", False), f"physical card disappeared: {name}"
                        returned[name] += 1
                gained = Counter(name for key, (_card, name) in cards.items() if key not in self._cards)
                expected_supply = self._supply.copy()
                expected_supply.update(returned)
                expected_supply.subtract(gained)
                assert supply == expected_supply, "physical gains and returns do not match Supply changes"
            # Keep strong references so a lost object's id cannot be reused.
            self._cards, self._supply = cards, supply
        except Exception as error:
            self._annotate(error, state, step)
            raise

    @contextmanager
    def step(self, state, label):
        """Check conservation after an operation and annotate its own assertions."""
        try:
            yield
            self.check(state, label)
        except Exception as error:
            self._annotate(error, state, label)
            raise


def check_resources(state):
    """Cheap boundary checks that also work with non-Supply decks."""
    for name, remaining in state.supply.items():
        if remaining < 0:
            raise AssertionError(f"negative Supply count: {name}={remaining}")
    for pile, order in state.pile_order.items():
        if state.supply.get(pile) != len(order):
            raise AssertionError(f"pile accounting mismatch: {pile}")
    for seat, player in enumerate(state.players):
        for field in ("actions", "buys", "coins", "coin_tokens", "potions", "debt", "villagers", "favors"):
            value = getattr(player, field)
            # A -$1 token (capped at one) is applied at start of turn to the
            # zeroed coins, so -1 is a valid state until income offsets it.
            floor = -1 if field == "coins" else 0
            if value < floor:
                raise AssertionError(f"negative {field} for seat {seat}: {value}")


def check_outcome(outcome):
    """Independently regrade the immutable score record, including full ties."""
    if not outcome.scores or len(outcome.scores) != len(outcome.turns_taken):
        raise AssertionError("missing score or turn count")
    highest = max(outcome.scores)
    eligible = [i for i, value in enumerate(outcome.scores) if value == highest]
    fewest = min(outcome.turns_taken[i] for i in eligible)
    expected = () if outcome.truncated else tuple(
        i for i in eligible if outcome.turns_taken[i] == fewest
    )
    if expected != outcome.winners:
        raise AssertionError(f"wrong winners: {outcome.winners}, expected {expected}")


def play_checked(state, *, seed, closed=False):
    """Validate each phase. Full conservation requires a closed card inventory."""
    conservation = CardConservation(state, seed=seed) if closed else None
    check_resources(state)
    while not state.is_game_over():
        phase = state.phase
        turn = state.turn_number
        seat = state.current_player_index
        try:
            state.play_turn()
            check_resources(state)
            if conservation:
                conservation.check(state, phase)
        except Exception as error:
            error.add_note(f"seed={seed}, turn={turn}, seat={seat}, phase={phase}")
            raise


def check_gain(state, player, card, choices, source, sacrificed, spent):
    """Bound direct gains separately from nested reactions and repeated plays."""
    if choices is not None and not any(c.name == card.name for c in choices):
        raise AssertionError(f"{source} tried to gain {card.name} outside its legal menu")
    if source in {"Workshop", "Engineer", "Ironworks", "Anvil", "Artisan"}:
        coins = 5 if source == "Artisan" else 4
        potions = debt = 0
    elif source in {"Remodel", "Butcher"}:
        if sacrificed is None:
            raise AssertionError(f"{source} requires a trash before gaining")
        coins = state.get_card_cost(player, sacrificed) + (2 if source == "Remodel" else spent)
        potions, debt = sacrificed.cost.potions, sacrificed.cost.debt
    else:
        return
    if (state.get_card_cost(player, card) > coins or card.cost.potions > potions
            or card.cost.debt > debt):
        raise AssertionError(f"{source} cannot gain {card.name} at its current cost")
    play = getattr(state, "_pending_play_context", None)
    if play is not None and play.get("player") is player:
        # Card.on_play installs a separate dict on every play and restores
        # its parent on return. A nested Workshop gets its own allowance.
        used = play.setdefault("direct_gains", Counter())
        used[source] += 1
        if used[source] > (2 if source == "Engineer" else 1):
            raise AssertionError(f"{source} exceeded its gain limit in one play")
