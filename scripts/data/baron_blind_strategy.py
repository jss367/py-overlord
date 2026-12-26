from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule
from dominion.strategy.strategies.big_money import BigMoneyStrategy as _SeedBase


class Recommendation(_SeedBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = 'Baron Crossroads Challenger'
        self.description = '2 Laboratory + 2 Baron after Gold, Duchy 4, Estate 2'
        self.version = "1.0"

        self.gain_priority = [
            PriorityRule('Province'),
            PriorityRule('Duchy', PriorityRule.provinces_left('<=', 4)),
            PriorityRule('Estate', PriorityRule.provinces_left('<=', 2)),
            PriorityRule('Gold'),
            PriorityRule('Laboratory', PriorityRule.max_in_deck('Laboratory', 2)),
            PriorityRule('Baron', PriorityRule.max_in_deck('Baron', 2)),
            PriorityRule('Silver'),
        ]

        self.free_gain_priority = [
            PriorityRule('Baron', PriorityRule.max_in_deck('Baron', 2)),
            PriorityRule('Laboratory', PriorityRule.max_in_deck('Laboratory', 2)),
            PriorityRule('Gold'),
            PriorityRule('Silver'),
        ]

        self.card_decision_policies = None

        self.action_priority = [
            PriorityRule('Laboratory'),
            PriorityRule('Baron'),
        ]

        self.captain_target_priority = []

        self.band_of_misfits_target_priority = []

        self.treasure_priority = [
            PriorityRule('Gold'),
            PriorityRule('Silver'),
            PriorityRule('Copper'),
        ]

        self.trash_priority = [
            PriorityRule('Curse'),
            PriorityRule('Estate', PriorityRule.provinces_left('>', 2)),
            PriorityRule('Copper', PriorityRule.treasure_value_in_deck('>', 7)),
        ]

        self.bounty_hunter_exile_priority = []

        self.discard_priority = []

        self.landscapes = []

        self.way_policy = []

        self.multiplier_priority = []

def create_recommendation() -> EnhancedStrategy:
    return Recommendation()
