"""Frozen protocol of the confirmation run. Changing anything here changes the checkpoint key."""
N_CLIENTS = 3
TEST_SHARE = 0.20                       # outer random split; the test set stays at the server
VAL_SHARE = 0.20                        # inner split inside each client, used only to choose settings
N_BINS = 3                              # historical protocol: 3 equal-width bins, edges from training rows only
SEEDS = tuple(range(1, 43))             # the existing 42-seed set
PILOT_SEEDS = (1001, 1002, 1003)        # disjoint from SEEDS; used to debug and to size the run
REGIMES = ("RANDOM_PERM", "STRATIFIED", "DIRICHLET_0.5", "DIRICHLET_0.1", "UNEQUAL", "OVERLAP_BOOT")
STRATEGY_REGIMES = ("RANDOM_PERM", "DIRICHLET_0.5")
PRIMARY_POLICY = "STANDARD_VOTING"
TAUS = (0.9, 0.8, 0.7, 0.6)
KCOVER = (2, 3)
BOOT_M = 10
CONF_GLOBAL = (None, 0.5, 0.7, 0.9)
PARTIAL = (None, 0.5, 0.01)             # 0.01 = any rule with at least one satisfied condition
LOW_CONFLICT_SLACK_PP = 1.0
BIN_ABLATION = (2, 5)
LEARNING_FRACTIONS = (0.05, 0.1, 0.2, 1 / 3, 0.5, 0.75, 1.0)
REDUCT_MAX_FEATURES = 9
FEATURE_CAP = 6                         # historical "first six features" budget
