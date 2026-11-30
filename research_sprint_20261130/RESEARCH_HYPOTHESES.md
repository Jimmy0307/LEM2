# Research Hypotheses

每個假說都保留 Centralized 或 Fed IID 可能較佳的方向；不把既有觀察當成算法必然結果。

## H1 — 差異發生在 multi-client learning pipeline

**Hypothesis:** 固定 source rows、seed、split、discretization、test rows 與 policy 後，Centralized/Fed IID 的差異主要由 local-vs-global reduct、局部 rule induction、UNION 與其後 coverage/conflict resolution 產生。

**Evidence so far:** B01 one-client equivalence、B02 recombine parity、B03 equal-width parity 均通過。程式對多 client 分別 induction，再以 distinct rule key 做 UNION；Fed IID 和 Centralized 的 reduct domain 不同。

**Test to falsify:** 對相同 row IDs 執行 R0 all declared features、R1 shared global reduct、R2 local reduct；逐層比較 POS、reduct、rules、union、test predictions。若 reducer/rules/coverage 相同而 prediction 差異仍在，需檢查 default、rule order、weights 或 evaluator。

**Status:** pipeline mechanism supported; broad causal attribution NOT_VALIDATED.

## H2 — IID partition balances class counts but small class leftovers affect local tables

**Hypothesis:** stratified round-robin 使每類各 client counts 相差最多 1；總 client sizes 仍會因多個 class remainders 累積而不同。少於 client 數的類別不會出現在每個 client。

**Evidence so far:** code inspection plus 8/4/2 synthetic audit; client sizes 6/5/3, all row IDs disjoint and union exact.

**Test to falsify:** 匯出實際 client row IDs、每類 counts、class proportions、label-skew index、local POS 與 reduct；比對同一 train table 的 Centralized 及 Fed IID。

**Status:** algorithm property confirmed; historical 188-dataset client distributions NOT_VALIDATED because checkpoint export omitted local memberships/counts.

## H3 — More features do not have a universal monotonic effect on Conflict

**Hypothesis:** feature budget effect depends on dataset, binning, reduct mode, client allocation and policy. It may raise, lower or leave conflict unchanged.

**Evidence so far:** paired seed-38, same source rows and client partition hash. Wine Fed IID ALL_FEATURES conflict falls from 47.22% at F6 to 22.22% at F13, while test Accuracy rises from 75.00% to 88.89%. Breast Cancer Fed IID ALL_FEATURES conflict rises from 4.42% at F6 to 17.70% at F12 and 18.58% at F30. These are pilot cases, not a population law.

**Test to falsify:** complete F2/F4/F6/F8/F12/F16/Full nested prefixes with several predeclared feature orders, same seed rows/client allocations, separated ALL_FEATURES and exact reduct. Run after resource review.

**Status:** universal monotonicity claim contradicted by one paired pilot transition; general response function NOT_VALIDATED.

## H4 — Local POS can be larger than global POS under horizontal partitions

**Hypothesis:** local positive regions need not equal the pooled global positive region. Locally pure objects can become global-boundary objects if different clients attach different decisions to the same condition values.

**Evidence so far:** B07 fixed-condition fixture gives pooled local POS 10/10 and global POS 5/10; global POS object IDs are a subset of pooled local positive IDs. UNION produces three rules versus one pooled rule in that fixture.

**Test to falsify:** on source training tables, compute row-ID-bound local/global POS under the same B and cuts; do not substitute different reducts when checking subset inclusion.

**Status:** mathematical property demonstrated; real dataset counts remain NOT_VALIDATED.

## H5 — Low Conflict may coexist with high NoRule and low Coverage

**Hypothesis:** an apparently low conflict rate can arise because few test objects are covered. Report conflict/test, conflict/covered, coverage, NoRule, candidate coverage and class-conditioned accuracy together.

**Evidence so far:** the 83-dataset replay sample mean for Centralized Standard Voting A_ALL_RULES has overall conflict 2.34%, coverage 44.92% and NoRule 55.08%; Fed IID has 21.41%, 69.78% and 30.22%. Conflict-only accuracy is about 60.7% in both, while NoRule-default accuracy is about 51.5% in both.

**Test to falsify:** repeat by dataset/seed under exact common split, and report NOT_APPLICABLE whenever the condition denominator is zero.

**Status:** supported in replay sample; source protocol/head and exact feature metadata are absent from that export.

## H6 — Default-class tie-breaking can affect fallback predictions, not historical rule learning

**Hypothesis:** insertion-order-dependent class ties can change no-match fallback predictions, and possibly non-FIRST_MATCH tie resolution when the default belongs to the winner set.

**Evidence so far:** B04 initial failing tests showed row/client order changed default. The independent branch now uses deterministic type-name/repr tie ordering. The patch does not alter historical checkpoints.

**Test to falsify:** replay the same stored rules and test rows under old and deterministic default; measure affected no-rule rows and any policy ties. Keep historical and corrected results side by side.

**Status:** defect confirmed in synthetic tie cases; historical impact NOT_MEASURED.

## H7 — Federated Accuracy has no fixed direction relative to Centralized

**Hypothesis:** either protocol can perform better depending on data, local reductions, coverage, conflict rules and default behavior.

**Evidence so far:** historical aggregate and reused controlled pilots contain settings where Fed IID mean/seed accuracy is higher, tied, or lower. Woźniak et al. (2026) abstract also reports one specific federated LEM2 configuration outperforming its centralized counterpart.

**Test to falsify:** predeclare paired dataset/seed/protocol comparisons and include full coverage/conflict decomposition; do not select protocols or policies using Test.

**Status:** no universal direction assumed; full-scale paired inference pending.
