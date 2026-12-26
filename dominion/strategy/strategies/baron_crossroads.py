"""Purchase orders for the Baron and Crossroads kingdom."""

from dominion.strategy.enhanced_strategy import EnhancedStrategy, PriorityRule


class BaronCrossroads(EnhancedStrategy):
    def __init__(self, order, duchy=4, estate=2, wait=False):
        super().__init__()
        self.params = dict(order=order, duchy=duchy, estate=estate, wait=wait)
        self.name = "Baron and Crossroads"
        self.gain_priority = [
            PriorityRule("Province"),
            PriorityRule("Duchy", PriorityRule.provinces_left("<=", duchy)),
            PriorityRule("Estate", PriorityRule.provinces_left("<=", estate)),
        ]
        for card, cap in order:
            self.gain_priority.append(
                PriorityRule(card, PriorityRule.max_in_deck(card, cap))
            )
        actions = [
            "Laboratory",
            "Village",
            "Merchant",
            "Vassal",
            "Crossroads",
            "Smithy",
            "Moat",
            "Baron",
            "Counting House",
            "Bureaucrat",
            "Distant Lands",
            "Chancellor",
        ]
        names = {name for name, _ in order}
        self.action_priority = [
            PriorityRule(name, PriorityRule.card_in_hand("Estate"))
            if name == "Baron" and wait
            else PriorityRule(name)
            for name in actions
            if name in names
        ]
        self.treasure_priority = [PriorityRule(n) for n in ("Gold", "Silver", "Copper")]


def create_baron_and_crossroads() -> EnhancedStrategy:
    strategy = BaronCrossroads(
        [
            ("Gold", 99),
            ("Laboratory", 99),
            ("Baron", 2),
            ("Silver", 99),
            ("Crossroads", 3),
        ]
    )
    strategy.description = (
        "Open Baron and Silver on a 4/3 split. Play Laboratory and Crossroads before Baron. "
        "Buy up to two Barons and take Crossroads with spare coins."
    )
    return strategy
