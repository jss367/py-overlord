"""Exercise role composition, competition, play decisions and portable rules."""

from random import Random

from dominion.ai.gain_context import FreeGainContext
from dominion.analysis.draw_plans import draw_plans
from dominion.boards.loader import BoardConfig, load_board
from dominion.cards.registry import get_card
from dominion.reporting.strategy_pages import render_search_page
from dominion.runner import save_strategy_as_python
from dominion.simulation.adversarial_league import genome_signature
from tests.test_shared_card_tactics import make_state


def plans(board):
    return [player for _, player in draw_plans(board, Random(123))]


def full_plan():
    board = load_board("boards/butcher_sentry.txt")
    return next(
        p
        for p in plans(board)
        if len(p.action_priority) == 5 and "8 Laboratory" in p.description
    )


def test_search_varies_support_roles_independently_and_ignores_supply_order():
    board = load_board("boards/butcher_sentry.txt")
    policies = plans(board)
    assert len({genome_signature(p) for p in policies}) == 30
    assert [genome_signature(p) for p in policies] == [
        genome_signature(p) for p in plans(BoardConfig(board.kingdom_cards[::-1]))
    ]
    # Every nonempty subset of the four helpers appears at both sizes.
    combinations = {frozenset(r.card for r in p.action_priority) for p in policies}
    assert len(combinations) == 15
    assert all("Laboratory" in cards for cards in combinations)
    assert not plans(BoardConfig(["Smithy", "Artisan", "Throne Room"]))
    assert not plans(BoardConfig(["Colony", "Laboratory", "Market"]))


def test_substitutions_use_real_prices_for_free_gains_and_buys():
    board = BoardConfig(
        ["Hunting Party", "Junk Dealer", "Workshop", "King's Court", "Market"]
    )
    assert not any(s.free_gain_priority for s in plans(board))
    board.card_cost_reduction = 1
    policy = next(p for p in plans(board) if len(p.action_priority) == 5)
    targets = [r.card for r in policy.free_gain_priority]
    assert "Junk Dealer" in targets and "Hunting Party" in targets
    assert "King's Court" not in targets
    state, me = make_state(policy, board.kingdom_cards)
    me.deck.extend(get_card(name) for name in ["Hunting Party", "Hunting Party"])
    king, draw, buy, gold = map(
        get_card, ["King's Court", "Hunting Party", "Market", "Gold"]
    )
    assert policy.choose_gain(state, me, [king, draw, gold]) is king
    assert policy.choose_gain(state, me, [draw, buy]) is buy
    board.kingdom_cards.extend(
        ["Village", "Laboratory", "Festival", "Sentry", "Artisan"]
    )
    assert len(plans(board)) == 32


def test_saved_plan_uses_public_piles_and_distinguishes_purchases_from_gains(tmp_path):
    policy = full_plan()
    player = save_strategy_as_python(
        policy, tmp_path / "plan.py", "Plan", clean_for_publication=False
    )
    assert genome_signature(player) == genome_signature(policy)
    board = load_board("boards/butcher_sentry.txt")
    state, me = make_state(player, [*board.kingdom_cards, "Province", "Duchy"])
    lab, sentry, throne, artisan, province, duchy = map(
        get_card,
        ["Laboratory", "Sentry", "Throne Room", "Artisan", "Province", "Duchy"],
    )

    def take(card):
        me.deck.append(get_card(card.name))
        state.supply[card.name] -= 1

    def gain():
        context = FreeGainContext.build(state, me, "Artisan", destination="hand")
        return player.choose_free_gain(state, me, [lab, sentry, throne, duchy], context)

    choices = [province, artisan, lab, sentry]
    assert player.choose_gain(state, me, choices) is artisan
    take(artisan)
    assert gain() is sentry
    take(sentry)
    take(sentry)
    assert player.choose_gain(state, me, choices) is lab
    assert gain() is lab
    take(lab)
    assert player.choose_gain(state, me, choices) is artisan
    take(lab)
    assert gain() is throne
    take(throne)
    # A rival takes a copy. Avoid extra terminal purchases, but our own
    # purchases above didn't trigger the same response.
    state.supply["Artisan"] -= 1
    assert player.choose_gain(state, me, choices) is lab
    take(lab)
    take(lab)
    assert gain() is lab
    state.supply["Laboratory"] = 0
    assert player.choose_gain(state, me, choices) is province
    assert gain() is duchy

    page = render_search_page(
        player,
        board,
        dict(
            validation=dict(
                win_share=0.6, interval=[0.55, 0.65], games=400, status="improved"
            ),
            board="butcher_sentry.txt",
            promoted=True,
            search_games=6000,
            incumbent_name="Big Money",
        ),
    )
    assert "With Actions left" in page and "Sentry reveals" in page
    assert "(You do not own Throne Room or You own all copies removed from" in page


def test_topdeck_and_trashing_tactics_only_apply_when_enabled():
    strategy = full_plan()
    state, me = make_state(strategy, ["Province", "Laboratory"])
    ai = me.ai
    lab, estate, copper = map(get_card, ["Laboratory", "Estate", "Copper"])
    hand = [estate, lab, copper]
    me.actions = 1
    assert ai.choose_card_to_topdeck_from_hand(state, me, hand, "artisan") is estate
    assert ai.choose_card_to_topdeck_from_hand(state, me, hand, "other") is lab
    me.actions = 0
    assert ai.choose_card_to_topdeck_from_hand(state, me, hand, "artisan") is lab
    assert ai.choose_sentry_disposition(state, me, copper, hand) == "trash"
    me.deck = me.deck[:5]
    assert ai.choose_sentry_disposition(state, me, copper, hand) == "keep"
    state.supply["Province"] = 3
    assert ai.choose_sentry_disposition(state, me, estate, hand) == "discard"
    me.actions = 1
    strategy.card_decision_policies = None
    assert ai.choose_card_to_topdeck_from_hand(state, me, hand, "artisan") is lab
    assert ai.choose_sentry_disposition(state, me, copper, hand) is None
