"""Durations that wait for an event instead of the start of a turn."""

from .supply_piles import pile_members


def _claim(player, name):
    """Take every waiting play before a nested gain can claim the same effect."""
    plays = [c for c in player.duration if c.name == name]
    if plays:
        player.duration[:] = [c for c in player.duration if c.name != name]
    return plays


def _trash_source(state, owner, card):
    # A replay, virtual play or already moved card can still have an effect.
    if card in owner.in_play:
        owner.in_play.remove(card)
        state.trash_card(owner, card)


def _abundance(owner):
    owner.coins += 3
    owner.buys += 1


def reserve_gain_triggers(event, *, action, treasure, cost):
    state, player, gained = event.state, event.player, event.card
    if action:
        for card in _claim(player, "Abundance"):
            event.add(player, "abundance", lambda: _abundance(player), source=card)
    if gained.is_victory:
        cages = _claim(player, "Cage")
        if cages:
            # Keep the cards owned until end of turn. A Cage played during
            # these gain effects will have its own, later Victory trigger.
            player.cage_returns.extend(player.caged_cards)
            player.caged_cards.clear()
            for card in cages:
                event.add(
                    player,
                    "cage",
                    lambda c=card: _trash_source(state, player, c),
                    source=card,
                )
    if treasure and cost.coins >= 5:
        for owner in state.players:
            for card in _claim(owner, "Cutthroat"):
                event.add(
                    owner,
                    "cutthroat",
                    lambda p=owner: state._gain_random_loot(p),
                    source=card,
                )


def claim_searches(state, name):
    """Called after a removal. The last member of the whole pile must be gone."""
    if state.supply.get(name) != 0 or not any(p.duration for p in state.players):
        return []
    if name in state.non_supply_pile_names or state._is_ferryman_reserved_pile_name(
        name
    ):
        return []
    if any(state.supply.get(n, 0) for n in pile_members(state, name)):
        return []
    first = state.turn_player
    return [
        (owner, card)
        for owner in [first, *state.opponents_in_order(first)]
        for card in _claim(owner, "Search")
    ]


def resolve_search(state, owner, card):
    _trash_source(state, owner, card)
    state._gain_random_loot(owner)


def resolve_removal(state, name):
    """A trash, exile or exchange without a gain has no gain menu to join."""
    plays = claim_searches(state, name)
    if not plays:
        return
    previous, turn = state.current_player_index, state.reaction_turn_player_index
    try:
        if turn is None:
            state.reaction_turn_player_index = previous
        for owner, card in plays:
            state.current_player_index = state.players.index(owner)
            resolve_search(state, owner, card)
    finally:
        state.current_player_index, state.reaction_turn_player_index = previous, turn
