"""Client owns raw rows; sends extrema, class counts and learned rules."""
from backends import make_model

class Client:
    """One horizontal data partition with the shared feature schema."""
    def __init__(self, client_id, X, y, min_coverage=1, prism_backend='custom',
                 github_min_coverage=10, github_min_prob=.75):
        """Store local training records only."""
        self.client_id, self.X, self.y = client_id, X, y
        self.prism_backend = prism_backend
        self.model = make_model(prism_backend, min_coverage, github_min_coverage, github_min_prob)

    def statistics(self):
        """Produce feature min/max and aggregate class counts for server."""
        numeric = self.X.select_dtypes(include="number")
        return {"columns": list(self.X.columns), "minimum": numeric.min().to_dict(),
                "maximum": numeric.max().to_dict(), "class_counts": self.y.astype(str).value_counts().to_dict()}

    def learn(self, discretizer):
        """Apply broadcast bins, then induce local pure PRISM rules."""
        binned = discretizer.transform(self.X)
        if self.prism_backend == 'github':
            self.model.fit(binned, self.y, {name: len(edges)-1 for name, edges in discretizer.boundaries.items()})
        else:
            self.model.fit(binned, self.y)
        return self.model.rules
