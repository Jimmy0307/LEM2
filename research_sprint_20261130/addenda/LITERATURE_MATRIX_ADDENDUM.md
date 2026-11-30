# Literature Matrix Addendum: Features, Reducts, Coverage, Overlap, and Federated Rules

**Review date:** 2026-11-30  
**Purpose:** Extend `../LITERATURE_EVIDENCE_MATRIX.md` with primary sources that directly distinguish attribute-reduction criteria, rule coverage/overlap, and federated rule sharing. The original six sprint references remain in the parent matrix.

## Evidence categories

| Topic | Formal or empirical result in the literature | Relevance to this sprint | What it does not establish |
|---|---|---|---|
| Feature set and Positive Region | In Pawlak's classical decision table, adding condition attributes refines equivalence classes. For a fixed training universe and decision partition, this can only preserve or enlarge the training Positive Region. | Defines what the fixed-condition B07 mathematical check should test. | It says nothing by itself about test conflict, rule-set coverage, default predictions, or Accuracy monotonicity. |
| Reduct objective | A reduct is minimal relative to a stated preservation criterion: indiscernibility, a Positive Region/dependency degree, or another selected property. Horizontal decomposition methods can compute subreducts and combine them under their stated construction. | Supports reporting reduct mode, reduct size, POS, and rule results separately; “exact” is tied to the actual algorithm/objective. | A smaller or local reduct is not automatically more accurate, and a reduct under one criterion is not a universal minimum for all objectives. |
| Rule coverage and overlap | Coverage, confidence, generality, and rule overlap are distinct rule-set properties. Decision-set research explicitly optimizes accuracy and interpretability objectives that include coverage and overlap. | Supports decomposing coverage and prediction conflict rather than treating them as the same event. | A measured relationship in another rule learner is not a theorem about LEM2 or feature-count monotonicity. |
| Federated rule learning | Rule-sharing systems use distinct mechanisms such as global rule vocabularies, rule selection, or local activation. Published evidence is method- and dataset-specific. | Motivates controlled comparisons of local reducts, shared/global reducts, rule union, and prediction policy. | Federated results do not prove that Centralized or Fed IID must win in this implementation. |

## Added primary-source records

### 1. Attribute reduction and decision-rule properties

**APA:** Yao, Y., & Zhao, Y. (2008). Attribute reduction in decision-theoretic rough set models. *Information Sciences, 178*(17), 3356–3373. https://doi.org/10.1016/j.ins.2008.05.010

- **Official source / access:** [Elsevier ScienceDirect article and abstract](https://www.sciencedirect.com/science/article/abs/pii/S0020025508001540), DOI above. Publisher page is accessible; full text may require subscription. The authors' institutional copy is also available at [University of Regina](https://www2.cs.uregina.ca/~yyao/PAPERS/is_reduct_dtrs.pdf).
- **Question:** How should reducts be defined when rough-set rule models have multiple classification properties?
- **Method:** Decision-theoretic rough sets distinguish positive and boundary rules, and assess rule sets through syntactic and semantic properties.
- **Formal definitions:** A reduct is a subset of attributes that is jointly sufficient and individually necessary to preserve a specified property of an information table. The article treats confidence, coverage, generality, decision monotonicity, cost, and risk as separate criteria in probabilistic/decision-theoretic settings. Rule coverage is a measure of how much of the object universe a rule applies to; exact notation depends on the article's model.
- **Supports:** Reduct mode and rule coverage must be reported as separate axes; a reduct's meaning depends on its preservation objective.
- **Does not support:** It does not show that adding features raises or lowers prediction conflict or test Accuracy in LEM2/Fed IID.

### 2. Coverage and overlap in unordered decision sets

**APA:** Lakkaraju, H., Bach, S. H., & Leskovec, J. (2016). Interpretable decision sets: A joint framework for description and prediction. In *Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining* (pp. 1675–1684). Association for Computing Machinery. https://doi.org/10.1145/2939672.2939874

- **Official source / access:** [ACM DOI record](https://doi.org/10.1145/2939672.2939874); an accepted/open version is available through [PubMed Central](https://pmc.ncbi.nlm.nih.gov/articles/PMC5108651/).
- **Question:** How can a set of independent if-then rules jointly balance predictive accuracy and human interpretability?
- **Method:** The authors formulate decision-set learning as a joint objective over accuracy and interpretability properties, including rule conciseness, coverage, and overlap.
- **Formal definitions:** A decision set is a set of independently applicable rules. Coverage and overlap are measured over the examples/feature space under the paper's definitions; overlapping rules that predict different labels create ambiguity unless a resolution mechanism is specified.
- **Supports:** Antecedent overlap and prediction conflict are related but distinct: overlap can exist without conflicting decisions; disagreement among overlapping decisions is the relevant ambiguity for prediction.
- **Does not support:** The paper does not prove that adding a feature monotonically increases overlap, conflict, or test error; its learner and objective differ from this LEM2 experiment.

### 3. Rule-level knowledge sharing in heterogeneous federated learning

**APA:** Qin, Z., Shen, Q., Yang, L., Wang, Q., & Hu, Q. (2026). Towards rule-based knowledge sharing in federated learning. In *Proceedings of the 43rd International Conference on Machine Learning* (Proceedings of Machine Learning Research, Vol. 306, pp. 101642–101665). PMLR.

- **Official source / access:** [PMLR paper page and PDF](https://proceedings.mlr.press/v306/qin26g.html); open access. The official record provides the abstract and citation; no DOI is listed there.
- **Question:** How can clients with heterogeneous data/model representations share interpretable knowledge without averaging incompatible representations?
- **Method:** Rule-Based Federated Learning uses a rule network, selects sparse high-coverage beneficial rules for broadcasting, and lets each client activate rules relevant to its local classes.
- **Formal definition:** The paper's rule network supplies the shared representation and its rule-selection objective ranks rules for utility/coverage. It is not a rough-set Positive Region definition and is not the same algorithm as local LEM2 plus UNION in this repository.
- **Supports:** Rule vocabulary, selection, local activation, and client heterogeneity can change the behavior of a federated rule system; they should be measured as implementation-specific factors.
- **Does not support:** It does not establish a Centralized-over-FedIID ordering or a feature-count-to-conflict law for this repository.

## Integration with the six sprint references

| Existing sprint reference | Evidence role retained in the parent matrix | Sprint hypothesis it can inform | Boundary on inference |
|---|---|---|---|
| Pawlak (1982), *Rough sets*, DOI 10.1007/BF01001956 | Approximation space, lower/upper approximations, Positive Region. | Fixed-B global/local POS relation. | POS is a training-table property; no test-conflict or Accuracy monotonicity follows. |
| Inuiguchi & Miyajima (2007), DOI 10.1016/j.ejor.2005.11.054 | Rule induction from two decision tables. | Local versus pooled table rule differences. | Does not validate our UNION implementation or rank our policies. |
| Hońko (2016), DOI 10.1007/s00500-014-1554-8 | Horizontal decomposition for reduct computation. | Local/subtable reducts may differ from a pooled reduct. | Its decomposition theorem is not a claim that simple per-client reduct union equals a centralized reduct. |
| Grzymala-Busse & Stefanowski (2001), DOI 10.1002/1098-111X(200101)16:1%3C29::AID-INT4%3E3.0.CO;2-0 | Discretization integrated with LEM2 versus preprocessing. | Cut points and granularity may affect rule complexity and predictions. | Does not prescribe an accuracy or conflict direction for our equal-width cuts. |
| Holte, Acker, & Porter (1989), IJCAI-89 paper 130 | Small disjuncts can have elevated error in their studied learners/data. | Rule support/coverage may interact with reliability. | A small disjunct is not identical to a low-support LEM2 rule; no feature-count law follows. |
| Woźniak, Sousa, & Śnieżyński (2026), DOI 10.1007/978-3-032-29921-5_38 | Rule-based federated adaptation of LEM2/PRISM/RIPPER with shared discretization statistics (details in parent matrix and [AGH record](https://badap.agh.edu.pl/publikacja/168879)). | Shared discretization and rule-induction behavior are relevant experimental factors. | Healthcare datasets and that federation protocol do not directly validate our splits, IID allocator, or expected winner. |

## Hypothesis versus evidence ledger

- **Theory:** For the same finite training universe, the same decision partition, and fixed condition sets (B\subseteq C), the classical Positive Region satisfies `POS_B(D) ⊆ POS_C(D)`. This is the only monotonicity claim used here.
- **Research hypotheses:** More features may increase distinctions, alter discretization, change reducts and create or eliminate rule antecedent overlaps; local partitions may alter class support and the set of induced rules. These are plausible mechanisms, not literature-established directions for our data.
- **Observed experiment evidence:** The fixed-condition B07 synthetic test and the Wine/Breast Cancer pilot are recorded in `../LOCAL_GLOBAL_POS_ANALYSIS.csv` and `FEATURE_SCALING_WINE_BREAST_CANCER.csv`. They are implementation/data-specific observations.
- **Not inferred:** Neither the POS theorem nor the cited papers establish that test Conflict, NoRule, Coverage, or Accuracy changes monotonically with feature count.
