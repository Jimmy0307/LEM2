# Literature Evidence Matrix

這是對研究問題的文獻對照，不把論文結果當成 LEM2 專案程式或資料的實證。

## 1. Rough Sets

**APA**: Pawlak, Z. (1982). Rough sets. International Journal of Computer and Information Sciences, 11(5), 341–356. https://doi.org/10.1007/BF01001956

- 官方來源： [Springer DOI record](https://link.springer.com/article/10.1007/BF01001956)
- 全文狀態：Springer 頁面提供書目與摘要；另有公開的 [roughsets.org archival PDF](https://www.roughsets.org/bin/dfbc78ca430721d066774fefdc9066e1.pdf)，該副本不是 publisher-hosted OA。
- 問題與方法：以等價關係描述不可分辨物件，建立近似集合與不確定邊界。
- 數學定義：對 approximation space (U,R) 與 X⊆U，lower_R(X)={x∈U : [x]_R⊆X}；upper_R(X)={x∈U : [x]_R∩X≠∅}；boundary_R(X)=upper_R(X)−lower_R(X)。Decision table 的 POS_B(D)=各 decision class lower approximation 的聯集。
- 支持的假說：條件屬性改變時，等價類與 POS / Boundary 會改變；POS 可用來解釋 Reduct 為何不同。
- 不能直接推出：POS 在增加條件屬性時的單調性，不表示 Test Conflict、Rule Coverage 或 Accuracy 也單調。

## 2. Two Decision Tables

**APA**: Inuiguchi, M., & Miyajima, T. (2007). Rough set based rule induction from two decision tables. European Journal of Operational Research, 181(3), 1540–1553. https://doi.org/10.1016/j.ejor.2005.11.054

- 官方來源： [ScienceDirect article and abstract](https://www.sciencedirect.com/science/article/pii/S0377221706002037)
- 全文狀態：ScienceDirect 書目與摘要可讀；publisher 全文受權限限制。
- 問題與方法：把兩個 decision table 視為不同資訊來源，檢視規則被哪些資料表正向支持，以及是否和另一資料表衝突；論文列出單一資料表 rule induction 的七種型態。
- 數學定義：對 antecedent p 與 decision d，Support_i(p,d)={x∈U_i : p(x)∧d(x)}。文中第一層規則在一張表得到正向支持且不與另一表衝突；第二層規則在兩表都得到正向支持。這是論文規則層次的概述，不等同於本專案的 predictor formula。
- 支持的假說：跨 client 的規則應分開記錄來源支持與 cross-table conflict；不同來源規則聯集不必等同集中式規則集。
- 不能直接推出：不證明任意 Fed local reduct union 等於 centralized reduct，也不預測哪個模型 Accuracy 較高。

## 3. Horizontal Decomposition for Reducts

**APA**: Hońko, P. (2016). Attribute reduction: a horizontal data decomposition approach. Soft Computing, 20, 951–966. https://doi.org/10.1007/s00500-014-1554-8

- 官方來源： [Springer open-access article](https://link.springer.com/article/10.1007/s00500-014-1554-8)
- 全文狀態：Springer 標示 Open Access，全文可取得。
- 問題與方法：為降低 attribute-reduction 記憶體負擔，將 universe 切成 middle subtables，再依論文程序建立 final subtables；各 subtable 計算 subreducts，最後合併到 whole-table reduct set。
- 數學定義：資訊系統的 reduct B⊆A 保持 IND(B)=IND(A)，且任何 proper subset C⊂B 都不能保持相同 indiscernibility relation。decision table 使用相對 indiscernibility IND(B,d) 定義 relative reduct。
- 支持的假說：水平分割下的 reduct 組合要依明確數學條件及正確中間表格構造；可作為比較 local reduction 與 centralized reduction 的理論背景。
- 不能直接推出：論文的特定 subtable 建構與 merge 算法，不是把任意 client local reduct 直接 UNION；不支持本專案 Fed local reduct 必然重建 global reduct。

## 4. Discretization and Rule Induction

**APA**: Grzymala-Busse, J. W., & Stefanowski, J. (2001). Three discretization methods for rule induction. International Journal of Intelligent Systems, 16(1), 29–38. https://doi.org/10.1002/1098-111X(200101)16:1%3C29::AID-INT4%3E3.0.CO;2-0

- 官方來源： [Wiley article page](https://onlinelibrary.wiley.com/doi/abs/10.1002/1098-111X%28200101%2916%3A1%3C29%3A%3AAID-INT4%3E3.0.CO%3B2-0)
- 全文狀態：Wiley abstract available；另有 [KEEL full-text copy](https://sci2s.ugr.es/keel/pdf/specific/articulo/IJIS01.pdf)。
- 問題與方法：比較先用 conditional entropy 離散化後做 LEM2，及把離散化整合到 MODLEM 的 class-entropy / Laplacian-accuracy 方法。三種方法同一分類器用於 unseen examples。
- 數學定義：論文的離散化把 numeric values 映成 intervals；integrated methods 在 induction 中評估候選 interval split 的 entropy 或 Laplacian-based score。
- 支持的假說：cuts 和 bins 是可能影響規則複雜度與分類結果的上游變項；Centralized / Fed 比較應固定或直接比較 discretization。
- 不能直接推出：文章沒有建立「feature 越多，conflict 必然越多」或「bins 越多，test accuracy 必然提高」。

## 5. Small Disjuncts

**APA**: Holte, R. C., Acker, L., & Porter, B. W. (1989). Concept Learning and the Problem of Small Disjuncts. In Proceedings of the Eleventh International Joint Conference on Artificial Intelligence (pp. 813–817). IJCAI.

- 官方來源： [IJCAI paper page and PDF](https://ijcai.org/proceedings/1989/130)
- 全文狀態：IJCAI proceedings 全文可讀。
- 問題與方法：研究 rule/disjunct 覆蓋樣本很少時的錯誤率，並比較排除小 disjunct、不同 specificity bias 等方法。
- 數學定義：disjunct coverage 定義為它在 training examples 中正確分類的數量；low coverage disjunct 稱 small disjunct。
- 支持的假說：應檢查 Rule Support、長度及小支持規則與 rule-covered error 的關係，而不只看 rule count。
- 不能直接推出：低 support 的規則不一定錯；文章也不建立 feature count 與 conflict 的因果關係。

## 6. Rule-Based Federated Learning for Healthcare

**APA**: Woźniak, K., Sousa, J., & Śnieżyński, B. (2026). Rule-based federated learning for healthcare. In P. Neumann et al. (Eds.), Computational Science – ICCS 2026 (Lecture Notes in Computer Science, Vol. 16783, pp. 563–578). Springer. https://doi.org/10.1007/978-3-032-29921-5_38

- 官方來源： [AGH institutional record](https://badap.agh.edu.pl/publikacja/168879)；該頁給 DOI、摘要和書目。
- 全文狀態：AGH record 標示非 Open Access；可讀摘要，publisher 全文需授權。
- 問題與方法：評估 LEM2、PRISM、RIPPER 的 federated adaptation，以共享全域離散邊界統一 rule vocabulary；五個醫療資料集、2–5 clients、2–7 bins、五個 random splits。
- 數學定義：摘要未給新的 POS/Conflict 形式定義；其全域邊界由 aggregated feature statistics 建立共同離散化區間。
- 支持的假說：Centralized 不必然高於 Fed；摘要報告 federated LEM2 在該研究配置下高於 centralized，並達顯著差異；不同算法的結論也不同。
- 不能直接推出：不能驗證本專案 code correctness 或其結果；不能推論所有 dataset/split 下 Fed IID 較佳，也沒有 feature-count-to-conflict monotonicity 結論。
