from dominion.strategy.enhanced_strategy import EnhancedStrategy
from .base_strategy import BaseStrategy, PriorityRule


class BigMoneyStrategy(BaseStrategy):
    """Basic Big Money strategy implementation"""

    def __init__(self):
        super().__init__()
        self.name = "BigMoney"
        self.description = "Basic Big Money strategy"
        self.version = "1.0"

        # Define gain priorities
        self.gain_priority = [
            PriorityRule("Province"),
            PriorityRule("Gold"),
            PriorityRule("Silver"),
            PriorityRule("Copper"),
        ]

        # Define treasure priorities
        self.treasure_priority = [PriorityRule("Gold"), PriorityRule("Silver"), PriorityRule("Copper")]


def create_big_money() -> EnhancedStrategy:
    return BigMoneyStrategy()


def create_big_money_late_points() -> EnhancedStrategy:
    """A money control that passes on Copper and takes points late."""
    strategy = BigMoneyStrategy()
    strategy.name = "Big Money Late Points"
    strategy.description = (
        "Buy Provinces, Duchies at four Provinces left and Estates at two. "
        "Otherwise buy Gold or Silver and pass below $3."
    )
    strategy.gain_priority = [
        PriorityRule("Province"),
        PriorityRule("Duchy", PriorityRule.provinces_left("<=", 4)),
        PriorityRule("Estate", PriorityRule.provinces_left("<=", 2)),
        PriorityRule("Gold"),
        PriorityRule("Silver"),
    ]
    return strategy
