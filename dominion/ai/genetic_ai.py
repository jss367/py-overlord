from typing import TYPE_CHECKING, Optional

from dominion.ai.base_ai import AI
from dominion.ai import tactical_defaults
from dominion.ai.gain_context import FreeGainContext
from dominion.cards.base_card import Card
from dominion.strategy.card_policies import policy
from dominion.strategy.enhanced_strategy import EnhancedStrategy

if TYPE_CHECKING:  # Avoid circular imports at runtime
    from dominion.game.game_state import GameState


class GeneticAI(AI):
    """AI that uses a learnable strategy with improved heuristics."""

    def __init__(self, strategy: EnhancedStrategy):
        self.strategy = strategy
        self._name = f"GeneticAI-{id(self)}"

    @property
    def name(self) -> str:
        return self._name

    def choose_action(self, state: "GameState", choices: list[Optional[Card]]) -> Optional[Card]:
        valid_choices = [c for c in choices if c is not None]
        if not valid_choices:
            return None

        strategy_choices = (
            valid_choices
            if getattr(state, "_choosing_main_action_phase", False)
            else choices
        )
        return self.strategy.choose_action(state, state.current_player, strategy_choices)

    def choose_treasure(self, state: "GameState", choices: list[Optional[Card]]) -> Optional[Card]:
        valid_choices = [c for c in choices if c is not None]
        if not valid_choices:
            return None

        return self.strategy.choose_treasure(state, state.current_player, valid_choices)

    def choose_buy(self, state: "GameState", choices: list[Optional[Card]]) -> Optional[Card]:
        if not choices:
            return None

        return self.strategy.choose_gain(state, state.current_player, choices)

    def should_take_gold_mine_gold(self, state, player):
        hook = getattr(self.strategy, "should_take_gold_mine_gold", None)
        return hook(state, player) if hook else super().should_take_gold_mine_gold(state, player)

    def choose_continue_target(self, state, player, choices):
        hook = getattr(self.strategy, "choose_continue_target", None)
        return hook(state, player, choices) if hook else super().choose_continue_target(state, player, choices)

    def choose_inn_actions(self, state, player, choices):
        hook = getattr(self.strategy, "choose_inn_actions", None)
        return hook(state, player, choices) if hook else choices

    def choose_gain_effect(self, state, player, gained_card, choices):
        hook = getattr(self.strategy, "choose_gain_effect", None)
        return hook(state, player, gained_card, choices) if hook else super().choose_gain_effect(state, player, gained_card, choices)

    def choose_displace_exile(self, state, player, choices):
        hook = getattr(self.strategy, "choose_displace_exile", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_displace_exile(state, player, choices)

    def should_discard_for_hunting_lodge(self, state, player):
        hook = getattr(self.strategy, "should_discard_for_hunting_lodge", None)
        if hook is not None:
            return hook(state, player)
        return super().should_discard_for_hunting_lodge(state, player)

    def should_discard_exiled_copies(self, state, player, gained_card):
        hook = getattr(self.strategy, "should_discard_exiled_copies", None)
        if hook is not None:
            return hook(state, player, gained_card)
        return super().should_discard_exiled_copies(state, player, gained_card)

    def choose_camel_train_exile(self, state, player, choices):
        hook = getattr(self.strategy, "choose_camel_train_exile", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_camel_train_exile(state, player, choices)

    def should_gain_silver_for_wayfarer(self, state, player):
        hook = getattr(self.strategy, "should_gain_silver_for_wayfarer", None)
        if hook is not None:
            return hook(state, player)
        return super().should_gain_silver_for_wayfarer(state, player)

    def should_play_gamble_card(self, state, player, card):
        hook = getattr(self.strategy, "should_play_gamble_card", None)
        if hook is not None:
            return hook(state, player, card)
        return super().should_play_gamble_card(state, player, card)

    def choose_free_gain(self, state, player, choices, context):
        if context.source == "Butcher" and policy(self.strategy, "butcher").get("preserve_purchases"):
            province = next((c for c in choices if c.name == "Province"), None)
            if province:
                return province
        hook = getattr(self.strategy, "choose_free_gain", None)
        if hook is not None:
            return hook(state, player, choices, context)
        return super().choose_free_gain(state, player, choices, context)

    def choose_butcher_trash(self, state, choices):
        hook = getattr(self.strategy, "choose_butcher_trash", None)
        if hook:
            return hook(state, state.current_player, choices)
        if not policy(self.strategy, "butcher").get("preserve_purchases"):
            return self.choose_card_to_trash(state, choices)
        return tactical_defaults.province_upgrade(
            state, state.current_player, choices, spend_coffers=True
        )

    def choose_remodel_option(self, state, player, options):
        if policy(self.strategy, "remodel").get("preserve_purchases"):
            eligible = [(card, gain) for card, gains in options for gain in gains if gain.name == "Province"]
            material = tactical_defaults.province_upgrade(
                state, player, [c for c, _ in eligible], spend_coffers=False
            )
            if material is not None:
                return next(pair for pair in eligible if pair[0] is material)
            # Remodel is mandatory. Fall through to its usual trash and gain rules.
        hook = getattr(self.strategy, "choose_remodel_option", None)
        if hook is not None:
            return hook(state, player, options)
        return super().choose_remodel_option(state, player, options)

    def choose_anvil_option(self, state, player, treasures, choices):
        hook = getattr(self.strategy, "choose_anvil_option", None)
        if hook is not None:
            return hook(state, player, treasures, choices)
        target = self.choose_anvil_gain(state, player, choices)
        treasure = self.choose_anvil_treasure_to_discard(state, player, treasures)
        explicit_policy = getattr(self.strategy, "balanced_gain_source", None) == "Anvil" or any(
            getattr(self.strategy, name, None) is not None for name in (
                "choose_anvil_gain", "choose_anvil_treasure_to_discard"
            )
        )
        if explicit_policy:
            return treasure, target
        return tactical_defaults.choose_anvil_option(state, player, treasures, target)

    # Board-specific Nocturne decisions, with the normal AI as fallback.
    def choose_night(self, state, choices):
        hook = getattr(self.strategy, "choose_night", None)
        if hook is not None:
            return hook(state, state.current_player, choices)
        return super().choose_night(state, choices)

    def choose_card_to_gain_to_hand(self, state, player, choices, max_cost):
        hook = getattr(self.strategy, "choose_card_to_gain_to_hand", None)
        if hook is not None:
            return hook(state, player, choices, max_cost)
        return super().choose_card_to_gain_to_hand(state, player, choices, max_cost)

    def choose_card_to_gain_for_exorcist(self, state, player, trashed, choices):
        hook = getattr(self.strategy, "choose_card_to_gain_for_exorcist", None)
        if hook is not None:
            return hook(state, player, trashed, choices)
        return super().choose_card_to_gain_for_exorcist(state, player, trashed, choices)

    def choose_cards_to_trash_for_monastery(self, state, player, choices, count):
        hook = getattr(self.strategy, "choose_cards_to_trash_for_monastery", None)
        if hook is not None:
            return hook(state, player, choices, count)
        return super().choose_cards_to_trash_for_monastery(state, player, choices, count)

    def choose_secret_cave_discards(self, state, player):
        hook = getattr(self.strategy, "choose_secret_cave_discards", None)
        if hook is not None:
            return hook(state, player)
        return super().choose_secret_cave_discards(state, player)

    def choose_treasures_to_set_aside_for_crypt(self, state, player, treasures):
        hook = getattr(self.strategy, "choose_treasures_to_set_aside_for_crypt", None)
        if hook is not None:
            return hook(state, player, treasures)
        return super().choose_treasures_to_set_aside_for_crypt(state, player, treasures)

    def choose_imp_action(self, state, player, choices):
        hook = getattr(self.strategy, "choose_imp_action", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_imp_action(state, player, choices)

    def choose_swindler_replacement(self, state, player, target, choices):
        hook = getattr(self.strategy, "choose_swindler_replacement", None)
        if hook is not None:
            return hook(state, player, target, choices)
        return super().choose_swindler_replacement(state, player, target, choices)

    def name_card_for_mystic(self, state, player):
        hook = getattr(self.strategy, "name_card_for_mystic", None)
        if hook is not None:
            return hook(state, player)
        return super().name_card_for_mystic(state, player)

    def choose_mastermind_action(self, state, player, choices):
        hook = getattr(self.strategy, "choose_mastermind_action", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_mastermind_action(state, player, choices)

    def choose_coffers_for_debt(self, state, player, maximum):
        hook = getattr(self.strategy, "choose_coffers_for_debt", None)
        if hook is not None:
            return hook(state, player, maximum)
        return super().choose_coffers_for_debt(state, player, maximum)

    def choose_minion_mode(self, state, player):
        hook = getattr(self.strategy, "choose_minion_mode", None)
        if hook is not None:
            return hook(state, player)
        return super().choose_minion_mode(state, player)

    def choose_sentry_disposition(self, state, player, card, revealed):
        hook = getattr(self.strategy, "choose_sentry_disposition", None)
        if hook is not None:
            return hook(state, player, card, revealed)
        if policy(self.strategy, "sentry").get("follow_trash_priority"):
            if self.strategy.choose_trash(state, player, [card]) is card:
                return "trash"
            return "discard" if card.is_victory and not card.is_action else "keep"
        return None

    def choose_card_to_topdeck_from_hand(self, state, player, choices, reason=None):
        hook = getattr(self.strategy, "choose_card_to_topdeck_from_hand", None)
        if hook is not None:
            return hook(state, player, choices, reason=reason)
        if reason == "artisan" and choices and policy(self.strategy, "artisan").get("keep_playable_draw"):
            # Draw now if possible, otherwise save a starter for next turn.
            if not player.actions:
                actions = [c for c in choices if c.is_action]
                if actions:
                    return max(actions, key=lambda c: (c.stats.actions > 0, c.stats.cards, c.stats.actions))
            return min(choices, key=lambda c: (c.is_action, c.is_treasure, c.stats.coins, c.stats.cards))
        return super().choose_card_to_topdeck_from_hand(state, player, choices, reason=reason)

    def choose_card_to_raze(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_raze", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_raze(state, player, choices)

    def choose_card_to_keep_from_raze(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_keep_from_raze", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_keep_from_raze(state, player, choices)

    # ---- Jerusalem board hooks (Governor / Ambassador / Scrying Pool) ----

    def choose_governor_option(self, state, player, options):
        hook = getattr(self.strategy, "choose_governor_option", None)
        if hook is not None:
            return hook(state, player, options)
        return super().choose_governor_option(state, player, options)

    def choose_card_to_ambassador(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_ambassador", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_ambassador(state, player, choices)

    def choose_ambassador_return_count(self, state, player, revealed, maximum):
        hook = getattr(self.strategy, "choose_ambassador_return_count", None)
        if hook is not None:
            return hook(state, player, revealed, maximum)
        return super().choose_ambassador_return_count(state, player, revealed, maximum)

    def choose_topdeck_or_discard(self, state, chooser, target, revealed, *, is_self):
        hook = getattr(self.strategy, "choose_topdeck_or_discard", None)
        if hook is not None:
            return hook(state, chooser, target, revealed, is_self=is_self)
        return super().choose_topdeck_or_discard(
            state, chooser, target, revealed, is_self=is_self
        )

    def choose_courtier_reveal(self, state, player, choices):
        hook = getattr(self.strategy, "choose_courtier_reveal", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_courtier_reveal(state, player, choices)

    def should_gain_from_trash_with_rogue(self, state, player, choices):
        hook = getattr(self.strategy, "should_gain_from_trash_with_rogue", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().should_gain_from_trash_with_rogue(state, player, choices)

    def should_reveal_trader(self, state, player, gained_card, *, to_deck):
        hook = getattr(self.strategy, "should_reveal_trader", None)
        if hook is not None:
            return hook(state, player, gained_card, to_deck=to_deck)
        return super().should_reveal_trader(state, player, gained_card, to_deck=to_deck)

    def choose_courtier_options(self, state, player, options, num_choices):
        hook = getattr(self.strategy, "choose_courtier_options", None)
        if hook is not None:
            return hook(state, player, options, num_choices)
        return super().choose_courtier_options(state, player, options, num_choices)

    def choose_squire_option(self, state, player, options):
        hook = getattr(self.strategy, "choose_squire_option", None)
        if hook is not None:
            return hook(state, player, options)
        if policy(self.strategy, "squire").get("support_actions"):
            if "actions" in options and any(state.is_action(c) for c in player.hand):
                return "actions"
            if "buys" in options and player.buys == 1 and player.coins >= 6:
                return "buys"
        return super().choose_squire_option(state, player, options)

    def choose_attack_to_gain_from_squire(self, state, player, choices):
        if policy(self.strategy, "squire").get("support_actions"):
            target = self.strategy.choose_action(state, player, [*choices, None])
            if target is not None:
                return target
        return super().choose_attack_to_gain_from_squire(state, player, choices)

    # Dark Ages decisions, with the shared tactics as fallback.
    def choose_card_to_trash_for_forager(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_trash_for_forager", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_for_forager(state, player, choices)

    def choose_storeroom_first_discards(self, state, player, hand):
        hook = getattr(self.strategy, "choose_storeroom_first_discards", None)
        if hook is not None:
            return hook(state, player, hand)
        return super().choose_storeroom_first_discards(state, player, hand)

    def choose_storeroom_second_discards(self, state, player, hand):
        hook = getattr(self.strategy, "choose_storeroom_second_discards", None)
        if hook is not None:
            return hook(state, player, hand)
        return super().choose_storeroom_second_discards(state, player, hand)

    def choose_card_to_trash_for_death_cart(self, state, player, cart, actions):
        hook = getattr(self.strategy, "choose_card_to_trash_for_death_cart", None)
        if hook is not None:
            return hook(state, player, cart, actions)
        return super().choose_card_to_trash_for_death_cart(state, player, cart, actions)

    def choose_graverobber_mode(self, state, player, options):
        hook = getattr(self.strategy, "choose_graverobber_mode", None)
        if hook is not None:
            return hook(state, player, options)
        return super().choose_graverobber_mode(state, player, options)

    def choose_card_to_trash_for_graverobber(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_trash_for_graverobber", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_for_graverobber(state, player, choices)

    def choose_card_to_gain_with_graverobber(self, state, player, choices, mode):
        hook = getattr(self.strategy, "choose_card_to_gain_with_graverobber", None)
        if hook is not None:
            return hook(state, player, choices, mode)
        return super().choose_card_to_gain_with_graverobber(state, player, choices, mode)

    def choose_card_to_discard_for_pillage(self, state, player, target, hand):
        hook = getattr(self.strategy, "choose_card_to_discard_for_pillage", None)
        if hook is not None:
            return hook(state, player, target, hand)
        return super().choose_card_to_discard_for_pillage(state, player, target, hand)

    def choose_card_to_trash_for_altar(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_trash_for_altar", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_for_altar(state, player, choices)

    def choose_card_to_gain_with_altar(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_gain_with_altar", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_gain_with_altar(state, player, choices)

    def should_discard_survivors_reveal(self, state, player, revealed):
        hook = getattr(self.strategy, "should_discard_survivors_reveal", None)
        if hook is not None:
            return hook(state, player, revealed)
        return super().should_discard_survivors_reveal(state, player, revealed)

    def choose_hunting_grounds_reward(self, state, player):
        hook = getattr(self.strategy, "choose_hunting_grounds_reward", None)
        if hook is not None:
            return hook(state, player)
        return super().choose_hunting_grounds_reward(state, player)

    def choose_count_first_mode(self, state, player, options):
        """None leaves the choice to Count's own default."""
        hook = getattr(self.strategy, "choose_count_first_mode", None)
        return hook(state, player, options) if hook is not None else None

    def choose_count_second_mode(self, state, player, options):
        hook = getattr(self.strategy, "choose_count_second_mode", None)
        return hook(state, player, options) if hook is not None else None

    def choose_mine_treasure(self, state, player, choices):
        hook = getattr(self.strategy, "choose_mine_treasure", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_mine_treasure(state, player, choices)

    def choose_mine_gain(self, state, player, choices):
        hook = getattr(self.strategy, "choose_mine_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_mine_gain(state, player, choices)

    def choose_kind_emperor_gain(self, state, player, choices):
        hook = getattr(self.strategy, "choose_kind_emperor_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_kind_emperor_gain(state, player, choices)

    def choose_anvil_gain(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        """Use an Anvil-specific policy when supplied, else the gain menu."""
        hook = getattr(self.strategy, "choose_anvil_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return self.choose_free_gain(state, player, choices,
            FreeGainContext.build(state, player, "Anvil", mandatory=False))

    def choose_anvil_treasure_to_discard(self, state, player, choices):
        hook = getattr(self.strategy, "choose_anvil_treasure_to_discard", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_anvil_treasure_to_discard(state, player, choices)

    # ---- Bilbao board hooks (Grotto / Shaman / Hermit / Wheelwright / ...) ----

    def choose_cards_to_set_aside_for_grotto(self, state, player, hand):
        hook = getattr(self.strategy, "choose_grotto_set_aside", None)
        if hook is not None:
            return hook(state, player, hand)
        return super().choose_cards_to_set_aside_for_grotto(state, player, hand)

    def choose_card_to_gain_from_trash_with_shaman(self, state, player, choices):
        """Strategy hook first, then the gain menu, then the safe default."""
        hook = getattr(self.strategy, "choose_shaman_gain", None)
        if hook is not None:
            pick = hook(state, player, choices)
            if pick is not None:
                return pick
        pick = self.strategy.choose_gain(state, player, choices)
        if pick is not None:
            return pick
        return super().choose_card_to_gain_from_trash_with_shaman(state, player, choices)

    def should_trash_fools_gold_for_gold(self, state, player):
        hook = getattr(self.strategy, "should_trash_fools_gold_for_gold", None)
        if hook is not None:
            return bool(hook(state, player))
        return super().should_trash_fools_gold_for_gold(state, player)

    def choose_wheelwright_discard(self, state, player, hand):
        hook = getattr(self.strategy, "choose_wheelwright_discard", None)
        if hook is not None:
            return hook(state, player, hand)
        return super().choose_wheelwright_discard(state, player, hand)

    def should_trash_with_hermit(self, state, player, choices):
        """Hermit's optional trash follows the strategy's trash list."""
        hook = getattr(self.strategy, "should_trash_with_hermit", None)
        if hook is not None:
            return hook(state, player, choices)
        return self.strategy.choose_trash(state, player, choices)

    def choose_card_to_gain_with_hermit(self, state, player, choices):
        """Hermit's mandatory $0-$3 gain follows the gain menu when it wants
        something; otherwise the generic default (best Action) applies."""
        hook = getattr(self.strategy, "choose_hermit_gain", None)
        if hook is not None:
            pick = hook(state, player, choices)
            if pick is not None:
                return pick
        pick = self.strategy.choose_gain(state, player, choices)
        if pick is not None:
            return pick
        return super().choose_card_to_gain_with_hermit(state, player, choices)

    def should_play_sheepdog(self, state, player, gained_card):
        hook = getattr(self.strategy, "should_play_sheepdog", None)
        if hook is not None:
            return bool(hook(state, player, gained_card))
        return super().should_play_sheepdog(state, player, gained_card)

    def should_play_falconer(self, state: "GameState", player, gainer, gained_card):
        hook = getattr(self.strategy, "should_play_falconer", None)
        if hook is not None:
            return bool(hook(state, player, gainer, gained_card))
        return super().should_play_falconer(state, player, gainer, gained_card)

    def choose_card_to_trash_for_knight_attack(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_trash_for_knight_attack", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_for_knight_attack(state, player, choices)

    def choose_card_to_trash_for_rogue_attack(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_trash_for_rogue_attack", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_for_rogue_attack(state, player, choices)

    def choose_action_to_discard_for_figurine(self, state, player, choices):
        hook = getattr(self.strategy, "choose_action_to_discard_for_figurine", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_action_to_discard_for_figurine(state, player, choices)

    def choose_treasure_to_discard_for_stables(self, state, player, choices):
        hook = getattr(self.strategy, "choose_treasure_to_discard_for_stables", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_treasure_to_discard_for_stables(state, player, choices)

    def choose_treasure_to_trash_for_spice_merchant(self, state, player, choices):
        hook = getattr(self.strategy, "choose_treasure_to_trash_for_spice_merchant", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_treasure_to_trash_for_spice_merchant(state, player, choices)

    def choose_spice_merchant_mode(self, state, player):
        hook = getattr(self.strategy, "choose_spice_merchant_mode", None)
        if hook is not None:
            return hook(state, player)
        return super().choose_spice_merchant_mode(state, player)

    def choose_armory_gain(self, state, player, choices):
        hook = getattr(self.strategy, "choose_armory_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_armory_gain(state, player, choices)

    def choose_artificer_discards(self, state, player, choices):
        hook = getattr(self.strategy, "choose_artificer_discards", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_artificer_discards(state, player, choices)

    def choose_artificer_gain_after_discard(self, state, player, choices, planned):
        hook = getattr(self.strategy, "choose_artificer_gain_after_discard", None)
        if hook is not None:
            return hook(state, player, choices, planned)
        return super().choose_artificer_gain_after_discard(state, player, choices, planned)

    def choose_artificer_gain(self, state, player, choices):
        hook = getattr(self.strategy, "choose_artificer_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_artificer_gain(state, player, choices)

    def choose_card_to_topdeck_for_scheme(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_topdeck_for_scheme", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_topdeck_for_scheme(state, player, choices)

    def choose_quartermaster_option(self, state: "GameState", player, mat, candidates):
        hook = getattr(self.strategy, "choose_quartermaster_option", None)
        if hook is not None:
            return hook(state, player, mat, candidates)
        return super().choose_quartermaster_option(state, player, mat, candidates)

    def choose_courier_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_courier_target", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_courier_target(state, player, choices)

    def choose_overlord_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_overlord_target", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_overlord_target(state, player, choices)

    def choose_captain_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_captain_target", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_captain_target(state, player, choices)

    def choose_band_of_misfits_target(self, state, player, choices: list[Card]) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_band_of_misfits_target", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_band_of_misfits_target(state, player, choices)

    def choose_quartermaster_gain(self, state, player, choices: list[Card]) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_quartermaster_gain", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_quartermaster_gain(state, player, choices)

    def quartermaster_take_all(self, state, player, mat: list[Card]) -> bool:
        hook = getattr(self.strategy, "quartermaster_take_all", None)
        if hook is not None:
            return bool(hook(state, player, mat))
        return super().quartermaster_take_all(state, player, mat)

    def choose_way(self, state: "GameState", card: Card, ways: list) -> Optional[object]:
        if hasattr(self.strategy, 'choose_way'):
            return self.strategy.choose_way(state, state.current_player, card, ways)
        return None

    def choose_torturer_attack(self, state: "GameState", player) -> bool:
        if hasattr(self.strategy, 'choose_torturer_response'):
            return self.strategy.choose_torturer_response(state, player)
        return super().choose_torturer_attack(state, player)

    def should_resolve_barge_now(self, state, player) -> bool:
        hook = getattr(self.strategy, "should_resolve_barge_now", None)
        if hook is not None:
            answer = hook(state, player)
            if isinstance(answer, bool):
                return answer
        return super().should_resolve_barge_now(state, player)

    def choose_sleigh_reaction(self, state, player, gained_card) -> Optional[str]:
        hook = getattr(self.strategy, "choose_sleigh_reaction", None)
        if hook is not None:
            return hook(state, player, gained_card)
        return super().choose_sleigh_reaction(state, player, gained_card)

    def choose_card_to_trash(self, state: "GameState", choices: list[Card]) -> Optional[Card]:
        if not choices:
            return None

        return self.strategy.choose_trash(state, state.current_player, choices)

    def choose_card_to_exile_for_bounty_hunter(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        """Use the strategy's Bounty Hunter order before the generic policy."""
        choice = self.strategy.choose_bounty_hunter_exile(state, player, choices)
        if choice is not None:
            return choice
        return super().choose_card_to_exile_for_bounty_hunter(
            state, player, choices
        )

    def choose_watchtower_reaction(
        self, state: "GameState", player, gained_card: Card
    ) -> Optional[str]:
        hook = getattr(self.strategy, "choose_watchtower_reaction", None)
        if hook is not None:
            return hook(state, player, gained_card)
        return super().choose_watchtower_reaction(state, player, gained_card)

    def choose_card_to_topdeck_for_clerk(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_card_to_topdeck_for_clerk", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_topdeck_for_clerk(state, player, choices)

    def should_play_clerk_reaction(
        self, state: "GameState", player, clerk: Card | None = None
    ) -> bool:
        hook = getattr(self.strategy, "should_play_clerk_reaction", None)
        if hook is not None:
            return bool(hook(state, player, clerk))
        return super().should_play_clerk_reaction(state, player, clerk)

    def choose_investment_mode(
        self, state: "GameState", player, can_trash_treasure: bool
    ) -> str:
        hook = getattr(self.strategy, "choose_investment_mode", None)
        if hook is not None:
            return hook(state, player, can_trash_treasure)
        return super().choose_investment_mode(state, player, can_trash_treasure)

    def choose_treasure_to_trash_for_investment(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_treasure_to_trash_for_investment", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_treasure_to_trash_for_investment(state, player, choices)

    # ------------------------------------------------------------------
    # Generic strategy-level overrides for per-card decisions. A strategy may
    # define any of these methods (same signature as the AI hook, minus
    # ``self``) to replace the tactical default.
    # ------------------------------------------------------------------
    def choose_steward_mode(self, state: "GameState", player) -> str:
        hook = getattr(self.strategy, "choose_steward_mode", None)
        if hook is not None:
            return hook(state, player)
        return super().choose_steward_mode(state, player)

    def choose_card_to_pass_for_masquerade(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_card_to_pass_for_masquerade", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_pass_for_masquerade(state, player, choices)

    def should_play_cultist_chain(self, state: "GameState", player) -> bool:
        hook = getattr(self.strategy, "should_play_cultist_chain", None)
        if hook is not None:
            return bool(hook(state, player))
        return super().should_play_cultist_chain(state, player)

    def choose_disciple_action_to_replay(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_disciple_action_to_replay", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_disciple_action_to_replay(state, player, choices)

    def should_exchange_traveller(self, state: "GameState", player, card: Card) -> bool:
        hook = getattr(self.strategy, "should_exchange_traveller", None)
        if hook is not None:
            return bool(hook(state, player, card))
        return super().should_exchange_traveller(state, player, card)

    def choose_teacher_token(self, state: "GameState", player, options: list[str]) -> str:
        hook = getattr(self.strategy, "choose_teacher_token", None)
        if hook is not None:
            return hook(state, player, options)
        return super().choose_teacher_token(state, player, options)

    def choose_gear_set_aside(self, state, player, choices):
        hook = getattr(self.strategy, "choose_gear_set_aside", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_gear_set_aside(state, player, choices)

    def choose_card_to_set_aside_for_haven(self, state, player, choices):
        hook = getattr(self.strategy, "choose_card_to_set_aside_for_haven", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_set_aside_for_haven(state, player, choices)

    def choose_cards_to_trash(self, state: "GameState", choices: list[Card], count: int) -> list[Card]:
        hook = getattr(self.strategy, "choose_cards_to_trash", None)
        if hook is not None:
            return hook(state, state.current_player, choices, count)
        return super().choose_cards_to_trash(state, choices, count)

    def choose_cards_to_discard(
        self, state: "GameState", player, choices: list[Card], count: int, *, reason=None
    ) -> list[Card]:
        hook = getattr(self.strategy, "choose_cards_to_discard", None)
        if hook is not None:
            return hook(state, player, choices, count, reason=reason)
        return super().choose_cards_to_discard(state, player, choices, count, reason=reason)

    def should_trash_copper_for_moneylender(self, state: "GameState", player) -> bool:
        hook = getattr(self.strategy, "should_trash_copper_for_moneylender", None)
        if hook is not None:
            return bool(hook(state, player))
        return super().should_trash_copper_for_moneylender(state, player)

    def should_keep_library_action(self, state: "GameState", player, card: Card) -> bool:
        hook = getattr(self.strategy, "should_keep_library_action", None)
        if hook is not None:
            return bool(hook(state, player, card))
        return super().should_keep_library_action(state, player, card)

    def choose_card_to_trash_with_junk_dealer(
        self, state: "GameState", player, choices: list[Card]
    ) -> Optional[Card]:
        hook = getattr(self.strategy, "choose_card_to_trash_with_junk_dealer", None)
        if hook is not None:
            return hook(state, player, choices)
        return super().choose_card_to_trash_with_junk_dealer(state, player, choices)
