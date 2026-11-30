import pandas as pd

from roughset.evaluation import majority_class, majority_class_from_clients
from fedrs.predict import build_context, match_matrix, resolve
from roughset.core import Rule


def test_centralized_default_tie_is_stable_under_row_order():
    first_order = pd.DataFrame({"label": ["beta", "alpha", "beta", "alpha"]})
    second_order = first_order.iloc[::-1].reset_index(drop=True)

    assert majority_class(first_order, "label") == "alpha"
    assert majority_class(second_order, "label") == "alpha"


def test_centralized_default_tie_preserves_native_label_type():
    tied = pd.DataFrame({"label": [2, 1]})
    result = majority_class(tied, "label")
    assert result == 1
    assert pd.api.types.is_integer(result)


def test_federated_default_tie_preserves_native_label_type():
    clients = {
        "client_a": pd.DataFrame({"label": [2]}),
        "client_b": pd.DataFrame({"label": [1]}),
    }
    result = majority_class_from_clients(clients, "label")
    centralized = majority_class(pd.concat(list(clients.values()), ignore_index=True), "label")
    assert result == 1
    assert pd.api.types.is_integer(result)
    assert type(result) is type(centralized)
    assert result == centralized


def test_federated_default_tie_is_stable_under_client_and_row_order():
    beta = pd.DataFrame({"x": [0, 1], "label": ["beta", "alpha"]})
    alpha = pd.DataFrame({"x": [0, 1], "label": ["alpha", "beta"]})
    beta_then_alpha = {"client_beta": beta, "client_alpha": alpha}
    alpha_then_beta = {"client_alpha": alpha, "client_beta": beta}
    reversed_rows = {"client_beta": beta.iloc[::-1], "client_alpha": alpha.iloc[::-1]}

    assert majority_class_from_clients(beta_then_alpha, "label") == "alpha"
    assert majority_class_from_clients(alpha_then_beta, "label") == "alpha"
    assert majority_class_from_clients(reversed_rows, "label") == "alpha"

    rules = (Rule((("x", "0"),), "beta"),)
    pooled = pd.concat([beta, alpha], ignore_index=True)
    ctx = build_context(rules, pooled, "label", "alpha")
    unseen = pd.DataFrame({"x": ["not-seen"]})
    assert resolve(match_matrix(unseen, rules), ctx, "SIMPLE_VOTING").tolist() == ["alpha"]
