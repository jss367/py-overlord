"""The policy trained, the policy saved, and the policy played should agree."""

from copy import deepcopy
import random
import runpy

import pytest

from dominion.ai.genetic_ai import GeneticAI
from dominion.analysis.strategy_library import find_compatible_strategies
from dominion.boards.loader import load_board
from dominion.cards.registry import get_card
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from dominion.simulation.genetic_trainer import GeneticTrainer
from dominion.simulation.strategy_battle import StrategyBattle
from dominion.simulation.structured_genome import KingdomInfo, normalize_menu
from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule, WayRule
from dominion.strategy.seed_policy import mutate_parameters
from dominion.strategy.strategy_loader import StrategyLoader
from tests.test_shared_card_tactics import make_state


@pytest.fixture(scope="module")
def loader():
    return StrategyLoader()


def reload_player(strategy, tmp_path):
    path = tmp_path / "winner.py"
    save_strategy_as_python(strategy, path, clean_for_publication=False)
    return runpy.run_path(str(path))["create_generatedstrategy"]()


def test_registered_policies_round_trip_including_constructor_settings(loader, tmp_path):
    for name in loader.list_strategies(include_retired=True):
        player = loader.get_strategy(name)
        restored = reload_player(player, tmp_path)
        assert genome_signature(player) == genome_signature(restored), name
        if player.parameter_limits:
            # A published winner can be injected in a new run and tuned again.
            neighbor = mutate_parameters(restored, 1, random.Random(5))
            assert neighbor.strategy_parameters() != player.strategy_parameters(), name
            assert genome_signature(neighbor) == genome_signature(reload_player(neighbor, tmp_path))


@pytest.mark.parametrize("board_name,player_name", [
    ("festival_laboratory", "UltimateDominion"),
    ("oslo", "Oslo Workers' Village Magnate Multi Colony Engine"),
    ("sentry_hunting_party", "Sentry Hunting Party Best Found"),
])
def test_saved_player_replays_decisions(loader, tmp_path, board_name, player_name):
    class RecordingAI(GeneticAI):
        def __init__(self, strategy):
            super().__init__(strategy)
            self.trace = []

        def choose_buy(self, state, choices):
            card = super().choose_buy(state, choices)
            self.trace.append(("buy", state.turn_number, getattr(card, "name", None)))
            return card

        def choose_action(self, state, choices):
            card = super().choose_action(state, choices)
            self.trace.append(("play", state.turn_number, getattr(card, "name", None)))
            return card

        def choose_free_gain(self, state, player, choices, context):
            card = super().choose_free_gain(state, player, choices, context)
            self.trace.append(("gain", state.turn_number, getattr(card, "name", None)))
            return card

    board = load_board(f"boards/{board_name}.txt")
    battle = StrategyBattle(board_config=board, log_folder=str(tmp_path), log_frequency=0)

    def replay(strategy):
        random.seed(96080000)
        ai = RecordingAI(strategy)
        opp = GeneticAI(loader.get_strategy("Big Money Late Points"))
        game = battle.run_game(ai, opp, board.kingdom_cards)
        assert ai.trace
        return ai.trace, game.outcome

    before = random.getstate()
    try:
        player = loader.get_strategy(player_name)
        restored = reload_player(player, tmp_path)
        assert replay(player) == replay(restored)
    finally:
        random.setstate(before)
        battle.close()


def test_seed_conditions_follow_reordered_rules(loader, tmp_path):
    strategy = loader.get_strategy("UltimateDominion")
    strategy.gain_priority.reverse()
    restored = reload_player(strategy, tmp_path)
    chapel = next(r for r in restored.gain_priority if r.card == "Chapel")
    state, player = make_state()
    state.turn_number = 1
    assert chapel.condition(state, player)
    player.hand = [get_card("Chapel")]
    assert not chapel.condition(state, player)


@pytest.mark.parametrize("combine", [PriorityRule.and_, PriorityRule.or_, PriorityRule.not_])
def test_unknown_predicate_cannot_be_silently_discarded(tmp_path, combine):
    condition = combine(lambda s, p: False)
    assert not hasattr(condition, "_source")
    player = EnhancedStrategy()
    player.gain_priority = [PriorityRule("Chapel", condition)]
    path = tmp_path / "previous_winner.py"
    path.write_text("previous")
    with pytest.raises(ValueError, match="gain_priority.*Chapel"):
        save_strategy_as_python(player, path)
    assert path.read_text() == "previous"


def test_way_predicate_identity_is_not_executable_source(tmp_path):
    player = EnhancedStrategy()
    condition = lambda s, p: True
    condition._source = "exit()"
    player.way_policy = [WayRule("Village", "Way of the Mole", condition)]
    with pytest.raises(ValueError, match="way_policy.*Village"):
        save_strategy_as_python(player, tmp_path / "bad.py")


def test_normalization_distinguishes_opaque_conditions_from_fallback():
    strategy = EnhancedStrategy()
    strategy.gain_priority = [
        PriorityRule("Village", lambda s, p: p.coins == 3),
        PriorityRule("Village", lambda s, p: p.coins == 4),
        PriorityRule("Village"),
    ]
    normalize_menu(strategy, KingdomInfo(["Village"]))
    assert len([r for r in strategy.gain_priority if r.card == "Village"]) == 3


def test_parameter_mutation_changes_a_real_buy_and_keeps_unlimited_caps(loader, tmp_path):
    strategy = loader.get_strategy("Suzhou Groundskeeper Engine")
    original = deepcopy(strategy.params)
    trainer = GeneticTrainer(["Groundskeeper", "Ironworks"], mutation_rate=1, log_folder=str(tmp_path))
    mutant = trainer._normalize(trainer._mutate(deepcopy(strategy)))
    assert strategy.params == original
    assert mutant.params["gold"] == original["gold"] == 99
    cap = min(original["groundskeeper"], mutant.params["groundskeeper"])
    state, player = make_state(names=("Groundskeeper", "Ironworks"))
    player.turns_taken = 4
    player.deck = [get_card("Groundskeeper") for _ in range(cap)]
    choices = [get_card("Groundskeeper"), get_card("Ironworks"), None]
    assert {s.choose_gain(state, player, choices).name for s in (strategy, mutant)} == {
        "Groundskeeper", "Ironworks"
    }
    # Even when all the displayed rules are unchanged, these are distinct.
    other = deepcopy(strategy)
    other.params["groundskeeper"] -= 1
    assert genome_signature(other) != genome_signature(strategy)


def test_reconstruction_updates_derived_state_and_preserves_parent(loader):
    parent = loader.get_strategy("Stables Highway Best Found")
    child = mutate_parameters(parent, 1, random.Random(17))
    assert child.caps["Margrave"] == child.params["margrave"] != parent.caps["Margrave"]
    assert mutate_parameters(parent, 0, random.Random(17)) is parent


def test_crossovers_keep_board_specific_settings_and_predicates(loader, tmp_path):
    trainer = GeneticTrainer(["Chapel", "Sentry"], log_folder=str(tmp_path))
    a = loader.get_strategy("Sentry Hunting Party Best Found")
    b = loader.get_strategy("Old Witch Rabble Best Found")
    assert genome_signature(trainer._crossover(a, b)) == genome_signature(a)
    plain = EnhancedStrategy()
    plain.gain_priority = [PriorityRule("Province")]
    seed = loader.get_strategy("UltimateDominion")
    assert genome_signature(trainer._crossover(plain, seed)) == genome_signature(plain)


def test_strategy_reuse_respects_required_piles(tmp_path, monkeypatch):
    board = load_board("boards/victoria_kingdom.txt")
    monkeypatch.chdir(tmp_path)
    def lucky_coin_entries(cards):
        return [e.name for e in find_compatible_strategies(iter(cards), top_k=100)
                if e.name.startswith("Lucky Coin")]
    assert not lucky_coin_entries(board.kingdom_cards)
    assert len(lucky_coin_entries([*board.kingdom_cards, "Tea House"])) == 2
