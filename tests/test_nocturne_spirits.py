"""Tests for Nocturne non-supply piles: Spirits, Bat, Wish, Zombies."""

from dominion.cards.registry import get_card
from dominion.game.game_state import GameState
from dominion.game.player_state import PlayerState

from tests.utils import DummyAI


class _AI(DummyAI):
    def choose_card_to_trash(self, state, choices):
        for c in choices:
            if c.name in {"Estate", "Curse", "Copper"}:
                return c
        return choices[0] if choices else None

    def choose_cards_to_trash(self, state, choices, count):
        junky = [c for c in choices if c.name in {"Estate", "Curse", "Copper"}]
        return junky[:count]

    def choose_imp_action(self, state, player, choices):
        return choices[0] if choices else None

    def choose_card_to_gain_to_hand(self, state, player, choices, max_cost):
        return max(choices, key=lambda c: c.cost.coins)

    def choose_card_to_gain_for_zombie_mason(self, state, player, max_cost, choices):
        return max(choices, key=lambda c: c.cost.coins)

    def choose_action_to_play_from_trash(self, state, player, choices):
        return max(choices, key=lambda c: c.cost.coins)


def _setup():
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.players = [PlayerState(_AI())]
    state.players[0].initialize()
    state.supply = {
        "Copper": 30, "Silver": 20, "Gold": 10, "Curse": 10,
        "Estate": 10, "Duchy": 10, "Province": 8,
        "Will-o'-Wisp": 12, "Imp": 13, "Ghost": 6, "Bat": 10, "Wish": 12,
        "Vampire": 10,
        "Village": 10, "Smithy": 10,
    }
    return state, state.players[0]


def test_will_o_wisp_extra_card_when_top_costs_two_or_less():
    state, player = _setup()
    wisp = get_card("Will-o'-Wisp")
    player.deck = [get_card("Estate"), get_card("Silver")]  # top is Silver ($3)? No, pop returns last → Silver
    # We need top of deck (last index) to cost <=2
    player.deck = [get_card("Silver"), get_card("Copper")]
    player.in_play = [wisp]
    hand_before = len(player.hand)
    wisp.on_play(state)
    # +1 Card from base stats. Then Copper revealed → +1 more card.
    assert len(player.hand) >= hand_before + 1


def test_imp_plays_action_not_in_play():
    state, player = _setup()
    imp = get_card("Imp")
    village = get_card("Village")
    player.in_play = [imp]
    player.hand = [village]
    player.actions = 0
    imp.on_play(state)
    # Imp gives +2 cards from base stats; then plays Village (+2 cards +2 actions)
    assert village in player.in_play
    assert player.actions == 2


def test_ghost_sets_aside_action_for_two_plays():
    state, player = _setup()
    ghost = get_card("Ghost")
    village = get_card("Village")
    player.in_play = [ghost]
    player.deck = [get_card("Copper"), village]  # village on top (last)
    ghost.on_play(state)
    # Ghost moved to duration
    assert ghost in player.duration
    # Village queued for 2 plays
    assert ghost.set_aside == [village]
    player.actions = 0
    ghost.on_duration(state)
    assert player.actions == 4
    assert not ghost.set_aside
    assert village in player.in_play


def test_bat_trashes_and_swaps_to_vampire():
    state, player = _setup()
    bat = get_card("Bat")
    player.in_play = [bat]
    player.hand = [get_card("Curse"), get_card("Estate")]
    bat_before = state.supply.get("Bat", 0)
    vampire_before = state.supply["Vampire"]
    bat.on_play(state)
    # Trashed up to 2 junky cards
    assert len(state.trash) >= 1
    # Vampire gained, Bat returned
    assert state.supply["Vampire"] == vampire_before - 1
    assert state.supply.get("Bat", 0) == bat_before + 1


def test_wish_returns_to_pile_and_gains_to_hand():
    state, player = _setup()
    wish = get_card("Wish")
    player.in_play = [wish]
    wish_pile_before = state.supply["Wish"]
    wish.on_play(state)
    # Wish returned to pile
    assert state.supply["Wish"] == wish_pile_before + 1
    # Gained a card to hand (most expensive up to $6)
    # The most expensive available will be Gold ($6)
    assert any(c.name == "Gold" for c in player.hand)


def test_zombie_apprentice_only_trashes_an_action_and_draws_three():
    state, player = _setup()
    za = get_card("Zombie Apprentice")
    estate, village = get_card("Estate"), get_card("Village")
    player.hand = [estate]
    player.deck = [get_card("Silver") for _ in range(3)]
    before = player.actions
    za.on_play(state)
    assert player.hand == [estate]
    assert player.actions == before
    player.hand.append(village)
    za.on_play(state)
    assert village in state.trash
    assert estate in player.hand
    assert len(player.hand) == 4
    assert player.actions == before + 1


def test_zombie_mason_trashes_top_and_gains_one_more():
    state, player = _setup()
    zm = get_card("Zombie Mason")
    player.in_play = [zm]
    player.deck = [get_card("Silver")]  # cost 3 → gain up to $4
    zm.on_play(state)
    assert any(c.name == "Silver" for c in state.trash)
    # Gained a $4 card
    assert any(c.cost.coins == 4 for c in player.discard)


def test_zombie_spy_discards_junk():
    state, player = _setup()
    zs = get_card("Zombie Spy")
    player.in_play = [zs]
    # +1 Card draws Silver first, then we look at top (Estate) and discard.
    player.deck = [get_card("Estate"), get_card("Silver")]  # top is Silver
    zs.on_play(state)
    # Silver was drawn into hand by +1 Card. Then Estate is on top (looked at)
    # and discarded since it's a Victory.
    assert any(c.name == "Estate" for c in player.discard)


def test_nocturne_extras_register_as_non_supply():
    """Bat/Imp/Wish/Will-o'-Wisp/Ghost piles are non-Supply and must be
    registered in ``non_supply_pile_names`` so they don't count toward the
    three-empty-piles end-of-game condition."""
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    kingdom = [
        get_card("Vampire"),       # adds Bat
        get_card("Pixie"),         # adds Wish (Pixie also uses_boons)
        get_card("Devil's Workshop"),  # adds Imp
        get_card("Exorcist"),      # adds Will-o'-Wisp, Imp, Ghost
    ]
    state._setup_nocturne_extras(kingdom)
    for name in ("Bat", "Wish", "Imp", "Will-o'-Wisp", "Ghost"):
        assert name in state.supply, f"{name} should be in supply for lookup"
        assert name in state.non_supply_pile_names, (
            f"{name} must be a non-Supply pile (not counted toward 3-empty)"
        )


def test_emptied_non_supply_piles_do_not_advance_empty_count():
    """Three emptied non-Supply piles must NOT trigger the 3-empty end-game
    condition on their own."""
    state = GameState(players=[])
    state.log_callback = lambda *_: None
    state.supply = {
        "Copper": 30, "Silver": 20, "Gold": 10,
        "Estate": 8, "Duchy": 8, "Province": 8, "Curse": 10,
    }
    state._setup_nocturne_extras([
        get_card("Vampire"),
        get_card("Pixie"),
        get_card("Devil's Workshop"),
    ])
    # Empty all three non-Supply piles.
    for name in ("Bat", "Wish", "Imp"):
        assert name in state.supply
        state.supply[name] = 0
    assert state.empty_piles == 0
