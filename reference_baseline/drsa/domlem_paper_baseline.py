"""
DOMLEM / DRSA Baseline
======================

What this file is
-----------------
This is a deliberately minimal, paper-faithful baseline for the core DRSA +
DOMLEM rule induction logic described by Greco, Matarazzo, Slowinski, and
Stefanowski (2001).

The goal is to keep the mathematical structure clear and easy to reason about:
- gain/cost-aware dominance
- upward/downward decision unions
- DRSA lower/upper/boundary approximations
- certain D>= and D<= rules
- original DOMLEM candidate selection and pruning logic

本檔案說明（中文）
------------------
此檔為 DRSA 與 DOMLEM 演算法的簡潔基線實作，忠實重現論文中的核心邏輯：
- 考慮 gain/cost 的偏好（較大為好或較小為好）
- 向上與向下的決策聯集（decision unions）
- DRSA 的 lower/upper/boundary 近似
- 從向上/向下聯集的 lower approximation 產生 certain 規則
- 原始 DOMLEM 的候選選擇與前件精簡流程

What this file is not
--------------------
This baseline intentionally omits the more advanced extensions typically added
later, such as:
- normalization / ECDF adapter
- alpha-beta weighted candidate scoring
- beam search
- sigmoid soft rule activation
- neural-network aggregation
- Monte Carlo optimization
- VC-DRSA relaxation

那些為延伸功能，應該以獨立 adapter 的形式加入，保留本 baseline 可被
還原（只需註解掉 adapter 呼叫即可回到原始實作）。

Implemented baseline
--------------------
1. Gain/cost-aware dominance relation
2. Upward and downward decision unions
3. DRSA lower/upper/boundary approximations
4. Certain D>= rules from lower approximations of upward unions
5. Certain D<= rules from lower approximations of downward unions
6. Original DOMLEM lexicographic candidate evaluation:
    first  |[E] ∩ G| / |[E]|
    tie -> |[E] ∩ G|
7. Antecedent pruning and threshold weakening using only observed values
8. Redundant-rule removal within each union
9. Reproduction of the paper's Table 1 dataset

中文重點摘要
-------------
1. 考慮 gain/cost 使支配關係正確反映偏好方向。
2. 從 lower approximation（確定屬於某一聯集的物件）生成 certain 規則。
3. DOMLEM 使用集合論上的精確覆蓋評分，並以觀察到的正例值來弱化門檻。

This baseline works directly on numerical criteria; no discretization step is
required.

Why this baseline can be slow or fail to scale
----------------------------------------------
The core computations below are intentionally written as plain Python loops
over `DataFrame.loc` lookups and `set` operations. That keeps the proof-of-
correctness version easy to inspect, but it also means:
- dominance is checked one pair at a time in Python
- rule coverage is recomputed from scratch for many candidate conditions
- boolean logic is expressed through Python sets, not vectorized arrays

Because of that design, this file is a reference baseline, not the CUDA-ready
implementation. The accelerated version should use boolean masks / matrices
and only convert back to Python sets at the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Literal, Sequence, Set, Tuple

import pandas as pd


Direction = Literal["gain", "cost"]
RuleSense = Literal["upward", "downward"]


# ---------------------------------------------------------------------------
# Core data structures
# ---------------------------------------------------------------------------
# These objects represent the minimal building blocks of the rule-learning
# procedure: a single condition, a rule, and the decision semantics attached to
# the rule.
#
# 中文說明：
# - `Condition` 表示單一條件（欄位 + 比較運算子 + 閾值）。
# - `Rule` 表示由多個 `Condition` 組成的前件，附帶方向（向上/向下）
#   與決策門檻、以及被覆蓋的物件集合（cover）。
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Condition:
    criterion: str
    operator: Literal[">=", "<="]
    threshold: float

    def __str__(self) -> str:
        return f"{self.criterion} {self.operator} {self.threshold:g}"


@dataclass
class Rule:
    conditions: List[Condition]
    sense: RuleSense
    decision_threshold: int
    cover: Set[object]

    def __str__(self) -> str:
        lhs = " AND ".join(str(c) for c in self.conditions)
        op = ">=" if self.sense == "upward" else "<="
        return f"IF {lhs} THEN Class {op} {self.decision_threshold}"


# ---------------------------------------------------------------------------
# Preference relation and dominance logic
# ---------------------------------------------------------------------------
# In DRSA, preference is not just absolute value comparison. A criterion may be
# either a gain criterion (bigger is better) or a cost criterion (smaller is
# better). The dominance relation then says that x dominates y when x is at
# least as good as y on every criterion in the considered subset of criteria.
#
# 中文說明：支配（dominance）意指「在所有考慮的準則上不比 Y 差」。
# 這裡以 `gain`/`cost` 來決定比較方向，確保比較符合偏好語意。
# ---------------------------------------------------------------------------

def at_least_as_good(
    a: float,
    b: float,
    direction: Direction,
) -> bool:
    """Return whether value a is at least as preferred as value b.

    中文：判斷在給定偏好方向（`gain` 或 `cost`）下，值 a 是否在偏好上
    不比值 b 差（即 a 是 "at least as good as" b）。
    """
    if direction == "gain":
        return a >= b
    if direction == "cost":
        return a <= b
    raise ValueError(f"Unknown direction: {direction}")


def dominates(
    df: pd.DataFrame,
    x: object,
    y: object,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
) -> bool:
    """
    x D_P y  <=>  x is at least as good as y on every criterion in P.

    中文：若對於 P 中的每個準則 q，x 在該準則上都不比 y 差，則 x 支配 y。
    函數使用 `at_least_as_good` 來根據 `gain`/`cost` 判斷比較方向。

    這個版本刻意保留 Python 迴圈與 `.loc` 存取，方便對照論文定義。
    但它也正是效能瓶頸：每次比較都會回到 Python 層，因此不適合直接
    拿去做 CUDA 加速。
    """
    return all(
        at_least_as_good(
            float(df.loc[x, q]),
            float(df.loc[y, q]),
            directions[q],
        )
        for q in criteria
    )


def dominating_set(
    df: pd.DataFrame,
    x: object,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
) -> Set[object]:
    """D_P^+(x): all y that dominate x.

    中文：回傳對象 x 的所有支配者（在 P 上不比 x 差的物件集合）。
    """
    return {
        y
        for y in df.index
        if dominates(df, y, x, criteria, directions)
    }


def dominated_set(
    df: pd.DataFrame,
    x: object,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
) -> Set[object]:
    """D_P^-(x): all y dominated by x.

    中文：回傳被 x 支配的物件集合（即在 P 上不比 x 好的物件）。
    """
    return {
        y
        for y in df.index
        if dominates(df, x, y, criteria, directions)
    }


# ---------------------------------------------------------------------------
# Decision class unions
# ---------------------------------------------------------------------------
# For a threshold class t, the upward union contains class t and all classes
# above it, while the downward union contains class t and all classes below it.
# These unions are the sets used as positive targets when inducing D>= and D<=
# rules in DRSA.
#
# 中文說明：向上聯集（Cl_t^>=）與向下聯集（Cl_t^<=）分別代表「至少屬於
# 類別 t 或以上」與「最多屬於類別 t 或以下」的物件集合，作為學習 certain
# 規則時的正例目標集合。
# ---------------------------------------------------------------------------

def upward_union(
    df: pd.DataFrame,
    decision_col: str,
    threshold_class: int,
) -> Set[object]:
    """Cl_t^>= = union of class t and all better classes.

    中文：回傳屬於類別 `threshold_class` 或更高類別的物件索引集合。
    """
    return set(df.index[df[decision_col] >= threshold_class])


def downward_union(
    df: pd.DataFrame,
    decision_col: str,
    threshold_class: int,
) -> Set[object]:
    """Cl_t^<= = union of class t and all worse classes.

    中文：回傳屬於類別 `threshold_class` 或更低類別的物件索引集合。
    """
    return set(df.index[df[decision_col] <= threshold_class])


# ---------------------------------------------------------------------------
# DRSA approximations
# ---------------------------------------------------------------------------
# A rough intuition:
# - lower approximation: objects that are unquestionably in the union
# - upper approximation: objects that could plausibly belong to the union
# - boundary: ambiguous objects between the two
#
# The definitions below follow the dominance-based rough set idea:
#   lower = all x whose dominating set stays inside the union
#   upper = all x whose dominated set intersects the union
#
# 中文說明：
# - Lower approximation（下確界）包含那些其所有支配者（更好或至少同等者）
#   都屬於聯集的物件，因此可以確定屬於該聯集。
# - Upper approximation（上確界）包含那些其被支配的物件（較差或等於者）
#   與聯集有交集的物件，因此可能屬於該聯集。
# - Boundary 為兩者差集，表示不確定的物件。
# ---------------------------------------------------------------------------

def upward_approximations(
    df: pd.DataFrame,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    decision_col: str,
    threshold_class: int,
) -> Tuple[Set[object], Set[object], Set[object], Set[object]]:
    """
    For upward union Cl_t^>=:

    lower = {x : D_P^+(x) subset Cl_t^>=}
    upper = {x : D_P^-(x) intersects Cl_t^>= != empty}
    boundary = upper - lower

    中文：針對向上聯集 Cl_t^>= 計算下/上確界與邊界，分別代表確定屬於、
    可能屬於與不確定的物件集合。
    """
    union = upward_union(df, decision_col, threshold_class)

    lower = {
        x
        for x in df.index
        if dominating_set(df, x, criteria, directions) <= union
    }

    upper = {
        x
        for x in df.index
        if dominated_set(df, x, criteria, directions) & union
    }

    return union, lower, upper, upper - lower


def downward_approximations(
    df: pd.DataFrame,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    decision_col: str,
    threshold_class: int,
) -> Tuple[Set[object], Set[object], Set[object], Set[object]]:
    """
    For downward union Cl_t^<=:

    lower = {x : D_P^-(x) subset Cl_t^<=}
    upper = {x : D_P^+(x) intersects Cl_t^<= != empty}
    boundary = upper - lower

    中文：針對向下聯集 Cl_t^<= 計算下/上確界與邊界。
    """
    union = downward_union(df, decision_col, threshold_class)

    lower = {
        x
        for x in df.index
        if dominated_set(df, x, criteria, directions) <= union
    }

    upper = {
        x
        for x in df.index
        if dominating_set(df, x, criteria, directions) & union
    }

    return union, lower, upper, upper - lower


# ---------------------------------------------------------------------------
# Rule coverage and condition semantics
# ---------------------------------------------------------------------------
# A rule condition is a threshold test on one criterion. For a given rule
# antecedent E, [E] denotes the set of objects satisfying all elementary
# conditions simultaneously.
#
# The helper below is intentionally simple: it does not do any fuzzy logic or
# probabilistic scoring. It only checks the crisp coverage induced by the rule.
#
# 中文說明：`covers_complex` 計算前件 E 的滿足集合 [E]，也就是同時滿足
# 所有 elementary condition 的物件集合，DOMLEM 的評分與最終覆蓋都基於该集合。
# ---------------------------------------------------------------------------

def covers_condition(df: pd.DataFrame, condition: Condition) -> Set[object]:
    """Return the set of objects satisfying a single elementary condition.

    中文：回傳滿足 `condition` 的物件索引集合（依資料中的欄位值與閾值
    比較）。

    這裡回傳的是 Python `set`，方便維持 baseline 的集合語意；但也因為
    每次都要重新建 set，導致大量重複計算。加速版應改成布林 mask。
    """
    if condition.operator == ">=":
        mask = df[condition.criterion] >= condition.threshold
    else:
        mask = df[condition.criterion] <= condition.threshold
    return set(df.index[mask])


def covers_complex(
    df: pd.DataFrame,
    conditions: Sequence[Condition],
) -> Set[object]:
    """[E]: all objects satisfying the conjunction E.

    中文：計算前件 E（多個 elementary condition 的合取）在資料集上的
    滿足集合，即同時滿足 E 中所有條件的物件索引集合。
    """
    covered = set(df.index)
    for condition in conditions:
        covered &= covers_condition(df, condition)
    return covered


def rule_operator(
    direction: Direction,
    sense: RuleSense,
) -> Literal[">=", "<="]:
    """
    Convert the abstract preference semantics into the literal comparison used
    on the raw data.

    Upward rules mean "at least as good as threshold":
      - gain criterion: x >= threshold
      - cost criterion: x <= threshold

    Downward rules mean "at most as good as threshold":
      - gain criterion: x <= threshold
      - cost criterion: x >= threshold

    中文：將抽象的偏好方向轉為在原始資料上使用的比較運算子。
    """
    if sense == "upward":
        return ">=" if direction == "gain" else "<="
    return "<=" if direction == "gain" else ">="


# ---------------------------------------------------------------------------
# Original DOMLEM candidate generation and scoring
# ---------------------------------------------------------------------------
# DOMLEM builds an antecedent by repeatedly selecting the best elementary
# condition from the currently relevant target set S. The "best" condition is
# chosen by the paper's original lexicographic score:
#   1) maximize coverage quality within the target set
#   2) if tied, choose the larger absolute overlap size
#
# This is intentionally faithful to the original algorithm rather than a modern
# weighted or probabilistic variant.
#
# 中文說明：候選閾值直接來自目前正例 S 的觀察值集合，這可確保門檻
# 為可解釋且在資料中可觀察到。評分以集合覆蓋品質（|[E]∩G|/|[E]|）為主，
# 平手時用實際命中數做次要比較。
# ---------------------------------------------------------------------------

def candidate_conditions(
    df: pd.DataFrame,
    S: Set[object],
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    sense: RuleSense,
) -> Iterable[Condition]:
    """
    Paper-faithful idea:
    for every criterion, use values of currently relevant positive objects S
    as candidate thresholds.

    中文：候選閾值直接來源於正例集合 S 中觀察到的值，確保門檻為可解釋
    且存在於資料中。
    """
    for q in criteria:
        operator = rule_operator(directions[q], sense)
        # Preserve deterministic order but do not add an extra score criterion.
        thresholds = sorted({float(df.loc[x, q]) for x in S})
        for threshold in thresholds:
            yield Condition(q, operator, threshold)


def evaluate_complex(
    df: pd.DataFrame,
    conditions: Sequence[Condition],
    G: Set[object],
) -> Tuple[float, int]:
    """
    Score an antecedent using the original DOMLEM lexicographic rule:
      1) maximize |[E] ∩ G| / |[E]|
      2) when tied, maximize |[E] ∩ G|

    This is a crisp set-based score, not a weighted or probabilistic score.

    中文：使用集合覆蓋品質作為首要評分指標（命中率），若命中率相同，
    則比較實際命中數。
    """
    cover = covers_complex(df, conditions)
    if not cover:
        return (-1.0, -1)
    hit = len(cover & G)
    return (hit / len(cover), hit)


def _is_better(
    candidate_score: Tuple[float, int],
    best_score: Tuple[float, int] | None,
) -> bool:
    """
    Compare ONLY the two criteria stated in the paper.
    If both are exactly tied, retain the first encountered candidate.

    中文：按照 (quality, hit_count) 的字典序比較候選與當前最佳。
    """
    if best_score is None:
        return True
    return candidate_score > best_score


# ---------------------------------------------------------------------------
# Minimality and pruning helpers
# ---------------------------------------------------------------------------
# After a candidate rule is formed, we simplify it in two ways:
#   (A) remove redundant elementary conditions
#   (B) weaken thresholds only to values that already appear in the positive
#       examples of the current approximation
#
# This keeps the rule compact while preserving the search domain used by the
# original DOMLEM procedure.
#
# 中文說明：弱化門檻時僅允許採用正例 B 中的值，避免引入只存在於負例的
# 閾值，這樣可重現論文例子並保持候選產生的一致性。
# ---------------------------------------------------------------------------

def minimize_conditions(
    df: pd.DataFrame,
    conditions: List[Condition],
    B: Set[object],
) -> List[Condition]:
    """
    Minimize the rule antecedent while staying inside the DOMLEM candidate domain.

    1. Remove elementary condition e whenever [E - {e}] remains a subset of B.
    2. Weaken thresholds using ONLY values observed in positive objects B.

    The second restriction matters. DOMLEM creates elementary conditions from
    positive objects in the currently considered approximation. Allowing a
    threshold taken only from a negative object would introduce a condition that
    the baseline search itself never generated.

    中文：先刪除冗餘條件，再嘗試把每個條件的閾值向弱的方向調整（但僅
    限於正例 B 中出現的值），最後再做一次刪除冗餘條件的掃描，確保
    規則簡潔且仍然只覆蓋 B 的子集。

    This reproduces the paper's illustrative rules more closely while respecting
    its broader minimal-rule definition ("subset of conditions and/or weaker
    elementary conditions").
    """
    E = list(conditions)

    # A. Delete redundant elementary conditions.
    changed = True
    while changed and len(E) > 1:
        changed = False
        for i in range(len(E)):
            trial = E[:i] + E[i + 1 :]
            if covers_complex(df, trial) <= B:
                E = trial
                changed = True
                break

    # B. Weaken each threshold, but only to values occurring in B.
    for i, cond in enumerate(list(E)):
        positive_values = sorted({float(df.loc[x, cond.criterion]) for x in B})

        if cond.operator == ">=":
            # Smaller threshold = weaker condition.
            candidates = [v for v in positive_values if v <= cond.threshold]
            candidates.sort()
        else:
            # Larger threshold = weaker condition.
            candidates = [v for v in positive_values if v >= cond.threshold]
            candidates.sort(reverse=True)

        for threshold in candidates:
            trial_cond = Condition(cond.criterion, cond.operator, threshold)
            trial = list(E)
            trial[i] = trial_cond
            if covers_complex(df, trial) <= B:
                E[i] = trial_cond
                break

    # C. A final deletion pass.
    changed = True
    while changed and len(E) > 1:
        changed = False
        for i in range(len(E)):
            trial = E[:i] + E[i + 1 :]
            if covers_complex(df, trial) <= B:
                E = trial
                changed = True
                break

    return E


# ---------------------------------------------------------------------------
# DOMLEM for one approximation B
# ---------------------------------------------------------------------------
# For a given target set B (one lower approximation), the algorithm works as
# follows:
#   1) repeatedly add the condition that best improves rule quality
#   2) stop when the current antecedent is contained in B
#   3) prune and weaken the final condition set
#   4) add the rule and remove the objects already covered by that rule
#
# This loop continues until B is exhausted. The resulting rules are then checked
# for redundancy at the union level.
#
# 中文說明：對每個 lower approximation（確定正例集合）使用此流程產生
# certain 規則，最後移除在該聯集中被其他規則覆蓋的多餘規則。
# ---------------------------------------------------------------------------

def find_rules(
    df: pd.DataFrame,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    B: Set[object],
    sense: RuleSense,
    decision_threshold: int,
) -> List[Rule]:
    """
    Find a complete set of certain rules covering approximation B.

    This follows the displayed DOMLEM find-rules scheme:
    G := B
    while G != empty:
        E := empty
        S := G
        grow E until [E] subset B
        minimize E
        add rule
        remove already-covered B objects from G

    中文：對於某個 lower approximation B，重複從 G（初始為 B）中建立前件，
    直到 G 被所有規則覆蓋。每次建立前件時都使用 candidate_conditions
    與 evaluate_complex 選出最佳 elementary condition，最後對前件做
    minimize 處理以去冗。
    """
    G = set(B)
    rules: List[Rule] = []

    while G:
        E: List[Condition] = []
        S = set(G)

        while not E or not (covers_complex(df, E) <= B):
            best_condition: Condition | None = None
            best_score: Tuple[float, int] | None = None

            for elem in candidate_conditions(
                df=df,
                S=S,
                criteria=criteria,
                directions=directions,
                sense=sense,
            ):
                if elem in E:
                    continue

                trial = E + [elem]
                trial_cover = covers_complex(df, trial)

                # A useful candidate must still cover at least one uncovered target.
                if not (trial_cover & G):
                    continue

                score = evaluate_complex(df, trial, G)
                if _is_better(score, best_score):
                    best_condition = elem
                    best_score = score

            if best_condition is None:
                raise RuntimeError(
                    "DOMLEM could not find a candidate condition. "
                    f"G={sorted(G)}, E={E}, sense={sense}"
                )

            E.append(best_condition)
            S &= covers_condition(df, best_condition)

        E = minimize_conditions(df, E, B)
        rule_cover = covers_complex(df, E)

        if not (rule_cover <= B):
            raise AssertionError("Internal error: induced certain rule is not pure.")
        if not (rule_cover & G):
            raise AssertionError("Internal error: rule does not reduce G.")

        rules.append(
            Rule(
                conditions=E,
                sense=sense,
                decision_threshold=decision_threshold,
                cover=rule_cover,
            )
        )

        covered_by_rules = set().union(*(r.cover for r in rules))
        G = B - covered_by_rules

    # Per-union non-redundancy: remove a rule if the remaining rules still cover B.
    i = 0
    while i < len(rules):
        other_cover: Set[object] = set()
        for j, rule in enumerate(rules):
            if i != j:
                other_cover |= rule.cover
        if B <= other_cover:
            rules.pop(i)
        else:
            i += 1

    return rules


# ---------------------------------------------------------------------------
# High-level certain-rule induction
# ---------------------------------------------------------------------------
# We apply the same DOMLEM procedure to every relevant upward and downward
# approximation, ordered from strongest to weakest class threshold.
#
# The important point is that we only induce rules from lower approximations,
# which guarantees that the generated rules are certain rules, not possible
# approximations.
#
# 中文說明：先處理強（高）門檻的聯集，這樣可以優先產生更具判斷力的規則，
# 再處理弱門檻，避免高階規則被低階規則干擾。
# ---------------------------------------------------------------------------

def induce_certain_rules(
    df: pd.DataFrame,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    decision_col: str,
) -> List[Rule]:
    """
    Induce:
    - certain upward D>= rules, strongest upward union first
    - certain downward D<= rules, strongest downward union first

    Possible and approximate rules are intentionally not in the baseline.

    中文：先對較強的向上聯集（高門檻）誘導規則，再對較強的向下聯集
    做同樣的處理，確保先得到判斷力高的 certain 規則。
    """
    classes = sorted(int(v) for v in df[decision_col].unique())
    all_rules: List[Rule] = []

    # Upward unions: strongest first, e.g. >=3 before >=2.
    for t in reversed(classes[1:]):
        _, lower, _, _ = upward_approximations(
            df, criteria, directions, decision_col, t
        )
        if lower:
            all_rules.extend(
                find_rules(
                    df,
                    criteria,
                    directions,
                    lower,
                    sense="upward",
                    decision_threshold=t,
                )
            )

    # Downward unions: strongest first, e.g. <=1 before <=2.
    for t in classes[:-1]:
        _, lower, _, _ = downward_approximations(
            df, criteria, directions, decision_col, t
        )
        if lower:
            all_rules.extend(
                find_rules(
                    df,
                    criteria,
                    directions,
                    lower,
                    sense="downward",
                    decision_threshold=t,
                )
            )

    return all_rules


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------
# A small helper for checking whether the decision ordering violates the basic
# dominance principle: if x dominates y, then x should not be assigned to a
# strictly worse class than y.
#
# 中文說明：此檢查用來找到資料中違反支配原則的物件對，利於排查標註或
# 數據問題。
# ---------------------------------------------------------------------------

def dominance_violating_objects(
    df: pd.DataFrame,
    criteria: Sequence[str],
    directions: Dict[str, Direction],
    decision_col: str,
) -> Set[object]:
    """
    Return objects participating in at least one dominance-principle violation:
    x dominates y but decision(x) < decision(y).
    Both x and y are marked.

    中文：回傳所有出現在支配違反（dominance violation）關係中的物件，
    有助於找出資料不一致或標註錯誤的案例。
    """
    bad: Set[object] = set()
    for x in df.index:
        for y in df.index:
            if x == y:
                continue
            if dominates(df, x, y, criteria, directions):
                if df.loc[x, decision_col] < df.loc[y, decision_col]:
                    bad.add(x)
                    bad.add(y)
    return bad


# ---------------------------------------------------------------------------
# Paper Table 1 dataset
# ---------------------------------------------------------------------------
# This is the canonical reproduction dataset from Greco et al. (2001). It is used
# to validate that the implementation recovers the expected dominance-based rule
# structure on a small, fully specified example.
#
# 中文說明：此為論文中的示例資料（3 個準則、3 個類別），用來驗證演算法
# 能否重現論文所示的近似與規則。
# ---------------------------------------------------------------------------

def paper_table_1() -> pd.DataFrame:
    """
    Table 1 from Greco et al. (2001), all q1/q2/q3 are gain criteria.
    Classes Cl1 < Cl2 < Cl3 are encoded as 1 < 2 < 3.

    中文：回傳論文 Table 1 的示例資料，作為驗證用的小型資料集。
    """
    return pd.DataFrame(
        {
            "q1": [
                1.5, 1.7, 0.5, 0.7, 3.0, 1.0, 1.0, 2.3, 1.0,
                1.7, 2.5, 0.5, 1.2, 2.0, 1.9, 2.3, 2.7,
            ],
            "q2": [
                3.0, 5.0, 2.0, 0.5, 4.3, 2.0, 1.2, 3.3, 3.0,
                2.8, 4.0, 3.0, 1.0, 2.4, 4.3, 4.0, 5.5,
            ],
            "q3": [
                12.0, 9.5, 2.5, 1.5, 9.0, 4.5, 8.0, 9.0, 5.0,
                3.5, 11.0, 6.0, 7.0, 6.0, 14.0, 13.0, 15.0,
            ],
            "Class": [
                2, 2, 1, 1, 3, 2, 1, 3, 1,
                2, 2, 2, 2, 1, 2, 3, 3,
            ],
        },
        index=list(range(1, 18)),
    )


# ---------------------------------------------------------------------------
# Baseline demo and verification script
# ---------------------------------------------------------------------------
# This block prints the paper dataset, checks dominance violations, shows the
# DRSA approximations, and then prints the final certain rules induced by the
# baseline algorithm.
#
# 中文說明：執行 `run_paper_demo()` 可以列印資料、檢查違反支配的物件、
# 顯示各聯集的下/上確界與邊界，最後列出誘導出的 certain 規則，便於手動
# 驗證結果是否與論文一致。
# ---------------------------------------------------------------------------

def run_paper_demo() -> None:
    """Run a small demo that prints data, approximations, and induced rules.

    中文：列印論文資料、檢查支配違反、顯示 DRSA 的上下確界與邊界，並
    列出從 lower approximation 誘導出的 certain 規則，方便手動比對論文
    中的結果。
    """

    df = paper_table_1()
    criteria = ["q1", "q2", "q3"]
    directions: Dict[str, Direction] = {
        "q1": "gain",
        "q2": "gain",
        "q3": "gain",
    }

    print("=== PAPER TABLE 1 ===")
    print(df)
    print()

    violations = dominance_violating_objects(
        df, criteria, directions, decision_col="Class"
    )
    print("Objects participating in dominance violations:")
    print(sorted(violations))
    print()

    print("=== DRSA APPROXIMATIONS ===")
    for t in [2, 3]:
        union, lower, upper, boundary = upward_approximations(
            df, criteria, directions, "Class", t
        )
        print(f"Upward Class >= {t}")
        print(" union   :", sorted(union))
        print(" lower   :", sorted(lower))
        print(" upper   :", sorted(upper))
        print(" boundary:", sorted(boundary))
        print()

    for t in [1, 2]:
        union, lower, upper, boundary = downward_approximations(
            df, criteria, directions, "Class", t
        )
        print(f"Downward Class <= {t}")
        print(" union   :", sorted(union))
        print(" lower   :", sorted(lower))
        print(" upper   :", sorted(upper))
        print(" boundary:", sorted(boundary))
        print()

    print("=== CERTAIN DOMLEM RULES ===")
    rules = induce_certain_rules(
        df, criteria, directions, decision_col="Class"
    )
    for i, rule in enumerate(rules, 1):
        print(f"R{i}: {rule}")
        print("    covers:", sorted(rule.cover))

    # -----------------------------------------------------------------------
    # OPTIONAL EXTENSION HOOKS - KEEP COMMENTED TO PRESERVE THIS BASELINE
    # -----------------------------------------------------------------------
    # df = ecdf_normalization_adapter(df, ...)
    # rules = alpha_beta_beam_adapter(df, ...)
    # soft_rule_matrix = sigmoid_activation_adapter(df, rules, ...)
    # nn_result = monotonic_nn_adapter(soft_rule_matrix, ...)
    #
    # If these lines are left commented, the code remains the original clean
    # DRSA + DOMLEM baseline. This is intentionally the reference version.
    # -----------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Real-data input adapter for your local CSV file
# ---------------------------------------------------------------------------
# This snippet is meant to be used with a real dataset such as:
#   <path to housing.csv>  (pass csv_path=... or set DRSA_HOUSING_CSV)
#
# The code below does three things:
# 1) reads the CSV
# 2) auto-detects the decision column and numeric criteria
# 3) runs the same DRSA + DOMLEM rule induction pipeline on your data
#
# If your CSV uses different column names, edit the candidate lists below.
# ---------------------------------------------------------------------------


def run_housing_demo(
    csv_path: str | None = None,
) -> None:
    """Run the DRSA/DOMLEM pipeline on a real CSV input file.

    This is the practical version for your local dataset. The CSV path is taken
    from ``csv_path`` or, if omitted, from the DRSA_HOUSING_CSV environment
    variable (public-release change: no machine-specific default path).

    Typical workflow:
        1. read CSV into a pandas DataFrame
        2. choose numeric criteria columns
        3. choose decision column with ordered classes
        4. label gain/cost direction for each criterion
        5. call induce_certain_rules(...)
    """
    if csv_path is None:
        import os

        csv_path = os.environ.get("DRSA_HOUSING_CSV")
        if not csv_path:
            raise ValueError("pass csv_path=... or set DRSA_HOUSING_CSV to a housing.csv file")
    df = pd.read_csv(csv_path)
    print(f"=== READING DATA FROM: {csv_path} ===")
    print(df.head())
    print()

    if df.empty:
        raise ValueError(f"The CSV file is empty: {csv_path}")

    # For this housing dataset, we want to predict house price level from the
    # numeric feature columns. We intentionally exclude `ocean_proximity` because
    # it is a categorical string column and the baseline DRSA implementation
    # expects numeric criteria.
    criteria = [
        "housing_median_age",
        "total_rooms",
        "total_bedrooms",
        "population",
        "households",
        "median_income",
    ]

    # Decision variable: median house value
    # The algorithm expects ordered integer classes, so we discretize the price
    # into 3 ordered bands using quantiles.
    decision_col = "median_house_value"

    missing = [col for col in criteria + [decision_col] if col not in df.columns]
    if missing:
        raise ValueError(
            f"Missing required columns in CSV: {missing}. "
            "Please check the column names in your housing dataset."
        )

    df_processed = df.loc[:, criteria + [decision_col]].dropna().copy()
    q_bins = pd.qcut(df_processed[decision_col], q=3, duplicates="drop")
    df_processed[decision_col] = pd.factorize(q_bins, sort=True)[0] + 1

    # In this housing task, all selected criteria are interpreted as "more is
    # better" for the dominance rule structure, except the age-like measure is
    # sometimes treated as a cost variable. Here we keep the model simple and
    # use gain for all criteria.
    directions: Dict[str, Direction] = {col: "gain" for col in criteria}

    print("Decision column:", decision_col)
    print("Criteria:", criteria)
    print("Directions:", directions)
    print("Decision classes after discretization:", sorted(df_processed[decision_col].unique()))
    print()

    rules = induce_certain_rules(
        df=df_processed,
        criteria=criteria,
        directions=directions,
        decision_col=decision_col,
    )

    print("=== CERTAIN RULES FROM REAL DATA ===")
    if not rules:
        print("No certain rules were produced. Check your decision classes or criteria.")
        return

    for i, rule in enumerate(rules, 1):
        print(f"R{i}: {rule}")
        print("    covers:", sorted(rule.cover))

    print()
    print("Tip: if your CSV uses different column names, edit the `decision_candidates`")
    print("and `criteria` list above to match your dataset.")


if __name__ == "__main__":
    # Switch to run_paper_demo() if you want to test the built-in paper dataset
    # instead of your CSV file.
    run_housing_demo()
