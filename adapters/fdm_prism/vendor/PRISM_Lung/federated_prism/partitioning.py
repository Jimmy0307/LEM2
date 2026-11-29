"""Split before computing any statistics; preserve every training row."""
import numpy as np
from sklearn.model_selection import train_test_split

def split_data(X, y, clients=3, test_size=0.2, seed=42, stratify=False):
    """Return client (X,y) pairs, held-out test pair, and auditable row indices.

    Random equal-load client partitioning is not class-stratified. Remainders
    make client sizes differ by at most one. Test split is random by default.
    """
    if isinstance(clients, bool) or not isinstance(clients, int) or clients < 2:
        raise ValueError("clients must be an integer >= 2")
    if not 0 < test_size < 1 or len(X) != len(y) or len(X) < clients+1:
        raise ValueError("Invalid split parameters")
    train, test = train_test_split(np.arange(len(X)), test_size=test_size,
        random_state=seed, stratify=y if stratify else None)
    if len(train) < clients:
        raise ValueError("Not enough training examples")
    parts = np.array_split(np.random.default_rng(seed).permutation(train), clients)
    local = [(X.iloc[i].reset_index(drop=True), y.iloc[i].reset_index(drop=True)) for i in parts]
    return local, (X.iloc[test].reset_index(drop=True), y.iloc[test].reset_index(drop=True)), {"train": train.tolist(), "test": test.tolist(), "clients": [i.tolist() for i in parts]}


def validate_partition(indices, rows, clients):
    """Validate imported historical row identities before using any data."""
    train, test, parts = indices["train"], indices["test"], indices["clients"]
    unused = indices.get("unused", [])
    all_rows = train + test + unused
    flat = [i for part in parts for i in part]
    if (len(parts) != clients or not train or not test or any(not p for p in parts)
            or any(type(i) is not int for i in all_rows + flat)
            or sorted(all_rows) != list(range(rows))
            or len(set(flat)) != len(flat) or sorted(flat) != sorted(train)):
        raise ValueError("Invalid imported partition: expected disjoint complete row identities")
    return {"train": train, "test": test, "clients": parts, "unused": unused}
