"""Split before computing any statistics; preserve every training row."""
import numpy as np
from sklearn.model_selection import train_test_split

def split_data(X, y, clients=3, test_size=0.2, seed=42, stratify=False):
    """Return client (X,y) pairs, held-out test pair, and auditable row indices.

    Random equal-load client partitioning is not class-stratified. Remainders
    make client sizes differ by at most one. Test split is random by default.
    """
    if clients not in (2, 3, 4, 5):
        raise ValueError("clients must be 2, 3, 4 or 5")
    if not 0 < test_size < 1 or len(X) != len(y) or len(X) < clients+1:
        raise ValueError("Invalid split parameters")
    train, test = train_test_split(np.arange(len(X)), test_size=test_size,
        random_state=seed, stratify=y if stratify else None)
    if len(train) < clients:
        raise ValueError("Not enough training examples")
    parts = np.array_split(np.random.default_rng(seed).permutation(train), clients)
    local = [(X.iloc[i].reset_index(drop=True), y.iloc[i].reset_index(drop=True)) for i in parts]
    return local, (X.iloc[test].reset_index(drop=True), y.iloc[test].reset_index(drop=True)), {"train": train.tolist(), "test": test.tolist(), "clients": [i.tolist() for i in parts]}
