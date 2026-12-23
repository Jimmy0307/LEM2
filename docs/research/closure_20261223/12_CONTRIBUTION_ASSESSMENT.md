# 12 研究貢獻定位

## 判斷：較適合作為**機制分析**，不適合作為新演算法論文

候選主軸「Decision Consistency and Effective Coverage Optimization in Federated LEM2」中，**Decision Consistency 有證據，Optimization 沒有**：在 random permutation 下，沒有任何策略被證明勝過「NoRule 就猜多數類別」。

建議題目：**聯邦 LEM2 中局部確定規則的全域不一致：資料異質性、規則衝突與覆蓋率的機制分析**
（*Locally Certain, Globally Inconsistent: A Mechanism Analysis of Rule Conflict and Coverage in Federated LEM2*）

## A. 已被實驗支持的發現

適用範圍：14 個公開資料集、3 個 Client、三等寬離散化。

1. Federated 優於 Local-only：+7.79 pp；NoRule 改猜多數類別後 +3.73 pp。
2. Label skew 降低 NoRule，卻大幅增加 Conflict：α=0.1 與 random permutation 相比，NoRule −6.4、Conflict +40.9、答對率 −13.4 pp。
3. NoRule 的成因依資料集而異。只用前 6 個特徵時，NoRule 平均增加 25.6 pp。
4. Random permutation 下，放寬規則、增加規則與篩選規則都未被證明勝過簡單對照（負面結果）。

## B. 已知的數學性質或既有演算法的自然結果（不可當成貢獻）

1. UNION 不會產生 NoRule；Coverage 不低於任一 Client；在同一列上，加入規則只會維持或增加 Conflict。
2. 在合併資料上確定的規則，至少在一個 Client 上也確定；反過來不成立。
3. 三個 Client 都有的規則，全域 confidence 必為 1。
4. 各 Client 的計數可以相加成全域 support 與 confidence。分散式關聯規則早已使用這個做法。
5. 「全域分箱 + 本地 LEM2 + UNION」已由 Wozniak 等人（2026）提出。
6. Partial matching 與以 support 投票是 LERS 的既有機制；放寬確定性屬於 variable precision／probabilistic rough set 的範圍。

## C. 本研究新增的方法與實作

這些是**分析工具與實證設計**的貢獻，不是新的學習演算法。

1. **NoRule 逐列歸因**：不枚舉規則，精確判定是否存在可命中的確定規則，並分成五種互斥原因。
2. **Conflict 的同列對照**：把 Federated 與 Centralized 的差距拆到各類測試列，區分「發生在衝突列」與「在衝突列上落後」。
3. **雙重對照**：每種 Coverage 策略都須與「基準 + 猜多數類別」比較，避免把少拒答誤認為進步。
4. 可重現的實驗與稽核資料，含負面結果。

## D. 尚未經外部驗證的探索性結果

1. Label skew 下，Federated 的落後幾乎全部發生在 Conflict 列（事後分析）。
2. α=0.5 時，刪除全域 confidence < 1 的規則並猜多數類別，答對率 74.9%，同樣猜多數類別的基準為 70.2%（+4.7 pp，13/14 同向）。元件都是既有的；同一批資料集已看過多次。
3. α=0.5 時，驗證選出的組合 E1 同樣猜多數類別時為 75.9%，比上一項多 0.96 pp（未校正 p = 0.035，`T40`）。大部分改善來自單一篩選。

## 四個重點議題

### NoRule 與 Conflict 的取捨
取捨確實存在，但兩個比率都不等於成績。α=0.1 的 NoRule 最低（2.2%），答對率也最低（60.6%）。應報告整條取捨曲線，不應只追求其中一個比率。

### Local Certainty 與 Global Consistency 的矛盾
這是目前證據最完整的機制：

- Random permutation 下，68.5% 的合併規則在本地確定、在全域不確定（confidence < 1）。
- 99.2% 的 Conflict 列至少命中一條這類規則。
- 刪除它們後，只剩 3.1% 的 Conflict 列仍有兩種決策；48.3% 只剩一種決策；**48.5% 變成沒有規則**。

所以刪除不可靠規則大約一半是解決衝突，一半是把 Conflict 變成 NoRule。這解釋了為什麼 random permutation 下篩選沒有幫助。nursery 只有 13.6% 變成沒有規則。

需注意：本地確定不保證全域確定，這本身是邏輯上的必然。有研究價值的是**比例、對成績的影響，以及隨異質性的變化**。

### Label skew 對規則品質的影響
Label skew 讓每個 Client 看到的反例變少，規則因此更容易「看似確定」。在兩邊都作答的列上，α=0.5 時 Federated 比 Centralized 低 7.6 pp，α=0.1 時低 17.2 pp；random permutation 下只有 0.6 pp 且不顯著。

### 規則可靠性與 Coverage 的多目標最佳化
現有證據不足以支持「提出有效的最佳化方法」。Random permutation 下的改善接近零；label skew 下的改善大多來自一個簡單的篩選。可以寫成取捨分析。

## 與最接近文獻的差異

| 文獻 | 已經做了什麼 | 本研究多了什麼 |
|---|---|---|
| Wozniak、Sousa、Sniezynski（2026）〔讀過全文〕 | 聯邦 LEM2／PRISM／RIPPER、全域等寬分箱、UNION、first-match、預設類別；5 個醫療資料集 | label skew、衝突機制、NoRule 歸因、同列對照 |
| Wan（2026，arXiv）〔僅讀搜尋摘要〕 | 聯邦規則集成（RuleFit） | 不同模型；本研究分析確定規則的不一致 |
| Zhang 與 Yu，LR-XFL〔僅讀搜尋摘要〕 | 指出合併邏輯規則會產生衝突，並依品質加權 | 不同模型；**「合併會衝突」不是新觀察** |
| Provost 與 Hennessy（1996）〔僅讀二手描述〕 | 分散式規則學習，本地規則再以全域統計檢查 | **「用全域統計篩選本地規則」的概念早已存在** |

**與 Wozniak 等人的一項不一致**：他們報告聯邦 LEM2 的 balanced accuracy 顯著高於集中式（p = 0.011）。本研究在同樣使用預設類別、random permutation 時，差距為 +0.31 pp，不顯著（p = 0.95）；α=0.5 時 Federated 反而低 6.01 pp（未校正 p = 0.035，`T39`）。兩者的資料集、分箱數與推論方式不同：他們以 25 個（資料集 × 切分）觀測檢定，本研究以 14 個資料集檢定。所以這是「未能一般化」，不是推翻。這個對照值得寫進論文。

檢索範圍有限。**找不到相同研究，不代表已證明新穎。** 正式引用前需讀完上述標示「僅讀摘要」的原文。

Sources:
- [Rule-Based Federated Learning for Healthcare](https://www.iccs-meeting.org/archive/iccs2026/papers/167830550.pdf)
- [Federated Rule Ensemble Method in Medical Data](https://arxiv.org/abs/2604.17956)
- [LR-XFL](https://arxiv.org/html/2308.12681)
- [Distributed Data Mining: Why Do More Than Aggregating Models](https://ijcai.org/proceedings/2007/425)（描述 Provost 與 Hennessy 的方法）
- [先前的文獻盤點](../redesign_20261116/LITERATURE_AND_NOVELTY_20261116.md)
