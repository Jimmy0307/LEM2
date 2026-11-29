"""Server accepts messages, without fitting on pooled training records."""
from collections import Counter
from aggregator import union_rules
from discretizer import GlobalDiscretizer
from inference import predict

class Server:
    """Coordinate one extrema broadcast and one rule union round."""
    def __init__(self, bins=4):
        """Initialize shared discretization and ordered global rules."""
        self.discretizer = GlobalDiscretizer(bins)
        self.rules = []
        self.majority_class = None

    def prepare(self, statistics): #彙整數值範圍 gobal min and max
        """Fit shared boundaries and compute majority from client class counts."""
        self.discretizer.fit_statistics(statistics)
        counts = Counter()
        for stat in statistics:
            counts.update(stat["class_counts"])
        if not counts:
            raise ValueError("No training labels")
        self.majority_class = sorted(counts, key=lambda label: (-counts[label], label))[0]
        return self.discretizer

    def aggregate(self, client_rules):
        """Collect client rules in supplied arrival order."""
        self.rules = union_rules(client_rules) # 1.條件與 class 相同，只保留一份. 目前:class 不同，兩條都保留。

    def predict(self, X):
        """Discretize held-out records and apply global first-match inference."""
        if self.majority_class is None:
            raise ValueError("Server not prepared")
        return predict(self.discretizer.transform(X), self.rules, self.majority_class)
