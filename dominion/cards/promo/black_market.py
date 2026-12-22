from typing import List

from ..base_card import Card, CardCost, CardStats, CardType


class BlackMarket(Card):
    """Provides +$2 and access to the Black Market deck."""

    def __init__(self):
        super().__init__(
            name="Black Market",
            cost=CardCost(coins=3),
            stats=CardStats(coins=2),
            types=[CardType.ACTION],
        )

    def play_effect(self, game_state):
        player = game_state.current_player

        reveal_count = min(3, len(game_state.black_market_deck))
        revealed_names: List[str] = [
            game_state.black_market_deck.pop(0) for _ in range(reveal_count)
        ]
        from ..registry import get_card

        revealed_cards = [get_card(name) for name in revealed_names]
        game_state.reveal_cards(player, revealed_cards)

        # Stay in the current phase. The normal Treasure phase would also
        # run start-of-Buy effects and change the phase after the last play.
        while game_state._voyage_can_play_from_hand(player):
            treasures = [c for c in player.hand if game_state.is_treasure(c)]
            if not treasures:
                break
            chosen = player.ai.choose_black_market_treasure(
                game_state, player, treasures + [None], list(revealed_cards)
            )
            if chosen not in treasures or not game_state.move_card_from_hand_to_play(
                player, chosen
            ):
                break
            game_state.play_treasure_indirectly(player, chosen)

        if not revealed_cards:
            return
        purchase = player.ai.choose_black_market_purchase(
            game_state, player, list(revealed_cards)
        )
        choice = next(
            (c for c in revealed_cards if c.name == getattr(purchase, "name", None)),
            None,
        )
        if choice and game_state.can_buy_from_black_market(player, choice):
            revealed_cards.remove(choice)
            self._complete_purchase(game_state, player, choice)
            game_state.log_callback(
                (
                    "action",
                    player.ai.name,
                    f"buys {choice.name} from the Black Market",
                    {},
                )
            )

        if revealed_cards:
            ordered = player.ai.order_cards_for_black_market_bottom(
                game_state, player, list(revealed_cards)
            )
            remaining = [c.name for c in revealed_cards]
            for card in ordered or []:
                if card.name in remaining:
                    game_state.black_market_deck.append(card.name)
                    remaining.remove(card.name)
            game_state.black_market_deck.extend(remaining)

    def _complete_purchase(self, game_state, player, card: Card) -> None:
        cost = game_state._purchase_coin_cost(player, card)
        coins_spent = min(player.coins, cost)
        tokens_spent = max(0, cost - coins_spent)

        player.bought_this_turn.append(card.name)
        player.coins_spent_this_turn += cost
        player.coins -= coins_spent
        player.coin_tokens -= tokens_spent
        player.potions -= card.cost.potions

        # Guilds Overpay: Black Market purchases trigger overpay just like a
        # normal buy (Doctor/Herald/Masterpiece/Stonemason).
        overpay_amount = game_state._prompt_overpay(player, card)

        card.on_buy(game_state)
        gained = game_state.gain_card(player, card, from_supply=False)
        player.debt += card.cost.debt

        if overpay_amount > 0:
            card.on_overpay(game_state, player, overpay_amount, gained_card=gained)

        game_state._handle_on_buy_in_play_effects(player, card, gained)
        if player.goons_played:
            player.vp_tokens += player.goons_played
        if getattr(player, "merchant_guilds_played", 0):
            player.coin_tokens += player.merchant_guilds_played
        game_state._trigger_haggler_bonus(player, card)
