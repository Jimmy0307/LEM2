# Global model 結果報告（nursery）

**結論：global model 的答對率是 96.9%，沒有規則（No-Rule）的比例只有 0.35%。** No-Rule 一律算錯。

**這一版是直接 80/20：沒有預先訓練，也沒有驗證集。** 有預先訓練的 80(60/20)/20 是[另一份報告](0B_PRETRAINED_60_20_20_REPORT.md)，兩版用相同的測試資料，答對率幾乎一樣（96.84% 對 96.87%）。

## 實驗流程總覽

| 步驟 | 做法 | 筆數 |
|---|---|---:|
| 1. 資料 | UCI nursery，只用這一個資料集，8 個特徵全部使用 | 12,960 |
| 2. 分給 Clients | 隨機打散，直接切三等份 | 每個 Client 4,320 |
| 3. 各 Client 再切 | 80% 用來產生規則 | 每個 Client 3,456 |
| | 20% 放到 Server | 共 2,592 |
| 4. 產生規則 | 各 Client 用自己全部的訓練資料跑 LEM2 | 每個約 300 條 |
| 5. Global model | Server 合併三份規則，移除重複 | 平均 722 條 |
| 6. 測試 | Global model 在 Server 的 2,592 筆上測試 | |

以不同的隨機打散重複 42 次，下列數字為平均 ± 標準差。

## 名詞與符號

| 符號 | 意思 | 本研究的數值 |
|---|---|---|
| $U$ | 全部資料 | 12,960 筆 |
| $C$ | 條件特徵 | 8 個：parents、has_nurs、form、children、housing、finance、social、health |
| $d$ | 決策（類別） | 5 種：not_recom、priority、spec_prior、very_recom、recommend |
| $U_k$ | 分給 Client $k$ 的資料，$k=1,2,3$ | 各 4,320 筆 |
| $L_k$ | Client $k$ 的訓練資料（80%） | 各 3,456 筆 |
| $S$ | Server 的測試資料（三個 20%） | 2,592 筆 |
| $R_k$ | Client $k$ 產生的規則 | 平均約 300 條 |
| $R$ | Global model 的規則 | 平均 722 條 |

**規則（rule）** 的形式是「如果 條件 1 且 條件 2 …，則 決策 $d$」。例如：如果 health=not_recom，則 not_recom。

以下每一步都列出做法、公式與數據。標示「第 1 次」的是 42 次分割中的第 1 次，用來示範計算；標示「42 次平均」的才是正式結果。

## 步驟 1：資料直接切三等份

**做法**：把 12,960 筆隨機打散，依序切成三等份，一份給一個 Client。不看類別，也不重複抽樣。

**公式**：

$$U_1\cup U_2\cup U_3=U,\qquad U_i\cap U_j=\varnothing\ (i\neq j),\qquad |U_k|=\frac{12960}{3}=4320$$

**數據**：三個 Clients 各 4,320 筆，每次分割都由程式檢查沒有遺漏、沒有重複。

## 步驟 2：每個 Client 再切 80% 與 20%

**做法**：各 Client 在自己的資料內再隨機打散，80% 留下來產生規則，20% 送到 Server 當測試資料。

**公式**：

$$|L_k|=0.8\times4320=3456,\qquad S=\bigcup_{k=1}^{3}(U_k\setminus L_k),\qquad |S|=3\times864=2592$$

**數據（第 1 次，各類別筆數）**：

| 類別 | Client 1 訓練 | Client 2 訓練 | Client 3 訓練 | Server 測試 | 合計 |
|---|---:|---:|---:|---:|---:|
| not_recom | 1,162 | 1,141 | 1,149 | 868 | 4,320 |
| priority | 1,138 | 1,169 | 1,112 | 847 | 4,266 |
| spec_prior | 1,060 | 1,065 | 1,101 | 818 | 4,044 |
| very_recom | 96 | 81 | 93 | 58 | 328 |
| recommend | 0 | 0 | 1 | 1 | 2 |
| **合計** | **3,456** | **3,456** | **3,456** | **2,592** | **12,960** |

## 步驟 3：每個 Client 用 LEM2 產生規則

### 3-1 粗糙集定義

| 名稱 | 公式 | 白話 |
|---|---|---|
| 不可分辨類 | $[x]=\{y\in L_k: a(y)=a(x),\ \forall a\in C\}$ | 8 個特徵完全相同的資料 |
| 概念 | $X_d=\{x\in L_k: \text{類別}(x)=d\}$ | 類別是 $d$ 的全部資料 |
| 下近似 | $\underline{C}X_d=\{x\in L_k:[x]\subseteq X_d\}$ | 能確定屬於 $d$ 的資料 |
| 屬性值區塊 | $[(a,v)]=\{x\in L_k: a(x)=v\}$ | 特徵 $a$ 的值是 $v$ 的資料 |
| 條件組合的區塊 | $[T]=\bigcap_{(a,v)\in T}[(a,v)]$ | 同時符合 $T$ 內所有條件的資料 |

**數據**：nursery 的每一筆特徵組合都不同，所以 $[x]=\{x\}$，下近似等於整個概念：$\underline{C}X_d=X_d$。也就是說，全部 3,456 筆訓練資料都用來產生規則，沒有任何一筆因為互相矛盾而被排除。

### 3-1b Reduct（特徵約簡）

**定義**：$A\subseteq C$ 是一組特徵，$POS_A$ 是只看 $A$ 就能確定類別的資料。

$$POS_A=\bigcup_{d}\underline{A}X_d$$

- **Reduct**：$POS_A=POS_C$，而且 $A$ 中任何一個特徵都不能再刪。
- **Core**：一定不能刪的特徵，$a\in CORE\iff POS_{C\setminus\{a\}}\neq POS_C$。

**做法**：本流程沒有執行 reduct，直接使用全部 8 個特徵。另外檢查 42 次分割、3 個 Clients，共 126 份訓練資料，逐一刪除每個特徵，計算有幾筆資料變成「其餘特徵相同、類別不同」。

**數據**（每份 3,456 筆）：

| 刪除的特徵 | 第 1 次，Client 1 | 126 份中最少 |
|---|---:|---:|
| health | 1,314 | 1,194 |
| has_nurs | 878 | 821 |
| parents | 393 | 322 |
| children | 184 | 155 |
| housing | 204 | 154 |
| social | 177 | 128 |
| form | 143 | 94 |
| finance | 68 | 34 |

每個特徵刪掉後都會出現矛盾，所以 8 個特徵都屬於 core，**唯一的 reduct 就是全部 8 個特徵**。在 nursery 上，做不做 reduct 結果都一樣。

### 3-2 LEM2 演算法

對每個類別 $d$，令 $B=\underline{C}X_d$，重複下列動作，直到 $B$ 的每一筆都被規則涵蓋：

1. 令 $G$ 為 $B$ 中還沒被涵蓋的資料，$T=\varnothing$。
2. 選一個條件 $t=(a,v)$ 加入 $T$：先選 $|[t]\cap G|$ 最大的；相同時選 $|[t]|$ 最小的；再相同時依名稱順序。
3. 更新 $G\leftarrow G\cap[t]$。如果 $[T]\subseteq B$ 還不成立，回到 2。
4. 刪除多餘條件：拿掉某個條件後 $[T]\subseteq B$ 仍成立，就刪掉它。
5. 得到規則「如果 $T$，則 $d$」。

最後刪除多餘的規則：某條規則涵蓋的資料已被其他規則完全涵蓋時，就刪掉它。

**規則的正確性**：$[T]\subseteq B$ 表示規則在自己的 Client 內沒有例外，信心度為 1：

$$\text{support}(r)=|[T]\cap X_d|,\qquad \text{confidence}(r)=\frac{|[T]\cap X_d|}{|[T]|}=1$$

### 3-3 實際計算（第 1 次，Client 1）

**例一：類別 not_recom（1,162 筆）**。health=not_recom 的 1,162 筆全部屬於此類別，所以一個條件就完成：

> 如果 health=not_recom，則 not_recom（support 1,162）

**例二：類別 priority（1,138 筆）的第一條規則**

| 選入順序 | 條件 $t$ | $\lvert[t]\rvert$ | $\lvert[t]\cap G\rvert$ | 符合目前全部條件 | 其中屬於 priority | 可以停止？ |
|---:|---|---:|---:|---:|---:|---|
| 1 | health=recommended | 1,164 | 669 | 1,164 | 669 | 否 |
| 2 | finance=convenient | 1,719 | 341 | 594 | 341 | 否 |
| 3 | housing=convenient | 1,152 | 131 | 205 | 131 | 否 |
| 4 | parents=great_pret | 1,199 | 55 | 64 | 55 | 否 |
| 5 | social=nonprob | 1,213 | 25 | 25 | 25 | 是 |

第 5 個條件加入後，符合的 25 筆全部是 priority，因此停止；檢查後沒有多餘的條件：

> 如果 health=recommended 且 finance=convenient 且 housing=convenient 且 parents=great_pret 且 social=nonprob，則 priority（support 25）

**數據（規則數）**：

| | Client 1 | Client 2 | Client 3 | 合計 |
|---|---:|---:|---:|---:|
| 第 1 次 | 309 | 317 | 318 | 944 |
| 42 次平均 | 296.4 | 302.4 | 300.2 | 899.0 |

## 步驟 4：Server 合併成 global model

**做法**：Server 收集三份規則，條件與決策都相同的只留一條。不修改規則，也不刪除互相衝突的規則。

**公式**：

$$R=R_1\cup R_2\cup R_3$$

**數據**：

| | 合併前 | 移除重複 | Global model |
|---|---:|---:|---:|
| 第 1 次 | 944 | 185 | 759 |
| 42 次平均 | 899.0 | 177.2 | 721.9 |

42 次平均的 721.9 條中，596.6 條只來自一個 Client，73.4 條來自兩個，51.9 條三個都有。平均每條規則有 5.1 個條件。表中各欄分別四捨五入，所以相減可能差 0.1。

## 步驟 5：用測試資料比對規則

**做法**：對 Server 的每一筆測試資料 $x$，找出所有條件都符合的規則 $M(x)$，再依這些規則的決策 $D(x)$ 分成三種情形。

**公式**：

$$M(x)=\{r\in R: x\ \text{符合}\ r\ \text{的全部條件}\},\qquad D(x)=\{\text{決策}(r): r\in M(x)\}$$

**數據**：

| 情形 | 定義 | 第 1 次 | 42 次平均 |
|---|---|---:|---:|
| 答案一致 | $\lvert D(x)\rvert=1$ | 2,051 筆（79.13%） | 80.67% |
| 規則衝突 | $\lvert D(x)\rvert\ge2$ | 529 筆（20.41%） | 18.98% |
| 沒有規則（No-Rule） | $\lvert M(x)\rvert=0$ | 12 筆（0.46%） | 0.35% |
| 合計 | | 2,592 筆 | 100% |

**No-Rule 的例子（第 1 次）**：parents=pretentious、has_nurs=less_proper、form=completed、children=1、housing=less_conv、finance=convenient、social=slightly_prob、health=recommended，真正類別是 very_recom。759 條規則中，最接近的一條也還差 1 個條件，所以沒有規則可用，直接算錯。

**衝突從哪裡來**：對每一筆衝突資料，檢查它是否在某個 Client 自己的規則中就已經衝突。

| 來源 | 第 1 次 | 42 次平均 | 比例 |
|---|---:|---:|---:|
| 至少一個 Client 自己的規則就已衝突 | 464 | 426.5 | 87% |
| 合併後才出現 | 65 | 65.5 | 13% |
| **衝突合計** | **529** | **492.1** | **100%** |

所以衝突主要不是合併造成的。原因是 LEM2 只保證規則對**自己的訓練資料**沒有例外，新的資料可能同時符合兩條答案不同的規則。條件完全相同、決策卻不同的規則很少，平均每次只有 0.6 組。

Server 合併時不刪除任何衝突的規則，衝突留到下一步用投票處理。

## 步驟 6：規則衝突時決定答案

**做法**：答案一致時直接採用。衝突時，替每個決策 $d$ 計分，選分數最高的。同分時，若其中包含整體訓練資料最多的類別（第 1 次是 not_recom），就選它；否則依名稱順序。No-Rule 不猜答案。

**先定義三個量**（$M_d(x)$ 是命中的規則中，決策為 $d$ 的那些）：

| 符號 | 公式 | 白話 |
|---|---|---|
| $\mathrm{Supp}(r)$ | 產生 $r$ 的 Client 中，符合 $r$ 的訓練資料 | 支持這條規則的資料；多個 Client 都有此規則時合併計算 |
| $W_d$ | $\sum_{r\in M_d(x)}\lvert \mathrm{Supp}(r)\rvert$ | 支持筆數的總和，重複的也算 |
| $V_d$ | $\left\lvert\bigcup_{r\in M_d(x)}\mathrm{Supp}(r)\right\rvert$ | 支持筆數，重複的只算一次 |
| $N_d$ | 三個 Clients 訓練資料中類別 $d$ 的筆數 | 類別大小 |

**六種計分方式**：

| 方法 | 決策 $d$ 的分數 |
|---|---|
| First Match | 不計分，採用第一條命中的規則（依 Client 1、2、3 的順序） |
| Simple Voting | $\lvert M_d(x)\rvert$，每條規則一票 |
| **Standard Voting** | $W_d$ |
| Global Strength | $V_d/N_d$ |
| Population Standard | $W_d\times\dfrac{V_d}{W_d}=V_d$ |
| Population Global | $\dfrac{V_d}{N_d}\times\dfrac{V_d}{W_d}$ |

後兩種是本專案先前自訂的方法，不是文獻上的標準方法。

**$W_d$ 與 $V_d$ 的差別（第 1 次的一筆資料）**：命中兩條 priority 規則，支持筆數是 76 與 24，所以 $W=100$；其中 8 筆同時支持兩條規則，所以 $V=92$。

**例一：衝突，投票後答對**。資料：parents=pretentious、has_nurs=less_proper、form=foster、children=2、housing=critical、finance=convenient、social=nonprob、health=not_recom，真正類別是 not_recom。

| 命中的規則 | 決策 | 支持筆數 |
|---|---|---:|
| finance=convenient 且 housing=critical 且 has_nurs=less_proper 且 parents=pretentious 且 children=2 | priority | 5 |
| health=not_recom | not_recom | 3,452 |

| 方法 | priority | not_recom | 答案 |
|---|---:|---:|---|
| First Match | 第一條命中 | | priority（錯） |
| Simple Voting | 1 | 1 | 同分，選最多的類別 not_recom（對） |
| Standard Voting | 5 | 3,452 | not_recom（對） |
| Global Strength | 5/3,419 = 0.0015 | 3,452/3,452 = 1 | not_recom（對） |

三個 Clients 都產生 health=not_recom 這條規則，支持筆數是 1,162＋1,141＋1,149＝3,452。

**例二：衝突，投票後答錯**。資料：parents=great_pret、has_nurs=proper、form=complete、children=3、housing=convenient、finance=convenient、social=problematic、health=recommended，真正類別是 priority。

| 命中的規則 | 決策 | 支持筆數 |
|---|---|---:|
| health=recommended 且 finance=convenient 且 social=problematic 且 housing=convenient 且 has_nurs=proper | priority | 29 |
| health=recommended 且 parents=great_pret 且 social=problematic 且 children=3 | spec_prior | 30 |

Standard Voting 是 29 比 30，選了 spec_prior，所以答錯。這類票數接近的衝突，是投票方法的限制。

## 步驟 7：計算答對率

**公式**（分母一律是全部 2,592 筆，No-Rule 算錯）：

$$\text{答對率}=\frac{\text{答案一致且答對}+\text{衝突且投票後答對}}{|S|}$$

$$\text{No-Rule 比例}=\frac{\text{No-Rule 筆數}}{|S|},\qquad \text{衝突比例}=\frac{\text{衝突筆數}}{|S|}$$

**數據（第 1 次，Standard Voting）**：

| 情形 | 筆數 | 答對 | 答錯 |
|---|---:|---:|---:|
| 答案一致 | 2,051 | 2,041 | 10 |
| 規則衝突 | 529 | 481 | 48 |
| No-Rule | 12 | 0 | 12 |
| **合計** | **2,592** | **2,522** | **70** |

$$\text{答對率}=\frac{2041+481}{2592}=97.30\%,\qquad \text{衝突也算錯}=\frac{2041}{2592}=78.74\%$$

**各類別（第 1 次）**：

| 真正類別 | 測試筆數 | 答對 | 該類答對率 | No-Rule |
|---|---:|---:|---:|---:|
| not_recom | 868 | 868 | 100.0% | 0 |
| spec_prior | 818 | 811 | 99.1% | 1 |
| priority | 847 | 808 | 95.4% | 7 |
| very_recom | 58 | 35 | 60.3% | 4 |
| recommend | 1 | 0 | 0.0% | 0 |

筆數少的類別答對率明顯較低，整體答對率看不出這一點。

## 步驟 8：重複 42 次取平均

**做法**：換 42 種隨機打散方式，步驟 1 到 7 全部重做，再計算平均與標準差。

**公式**（$A_i$ 是第 $i$ 次的答對率）：

$$\bar{A}=\frac{1}{42}\sum_{i=1}^{42}A_i,\qquad SD=\sqrt{\frac{1}{41}\sum_{i=1}^{42}(A_i-\bar{A})^2}$$

**數據**：答對率 96.9 ± 0.4%，最低 95.9%，最高 97.5%。

## 正式結果（42 次平均）

**測試資料命中規則的情形**

| 情形 | 比例 |
|---|---:|
| 命中的規則答案一致 | 80.7 ± 0.9% |
| 命中的規則互相衝突 | 19.0 ± 0.9% |
| **沒有規則（No-Rule）** | **0.35 ± 0.15%**（42 次中最高 0.73%） |

**答對率（No-Rule 算錯，分母為全部 2,592 筆）**

| 衝突的處理方式 | 答對率 |
|---|---:|
| 不處理，衝突也算錯 | 80.2 ± 0.9% |
| First Match | 94.7 ± 0.8% |
| Simple Voting | 95.6 ± 0.9% |
| **Standard Voting** | **96.9 ± 0.4%** |
| Global Strength | 96.8 ± 0.3% |
| Population Standard | 96.9 ± 0.4% |
| Population Global | 96.8 ± 0.3% |

後四種方法相差不到 0.1 個百分點，選哪一種影響不大。

## No-Rule 過高的問題

使用全部 8 個特徵後，No-Rule 是 0.35%。另一組對照只用前 6 個特徵，No-Rule 就升到 12.4%（該對照先切 80/20 再分三份；同一流程用全部特徵時也是 0.35%）。所以先前偏高，與特徵用得太少的影響一致。現在影響答對率較多的是規則衝突，占 19.0%。

## 資料量是否足夠

隨機抽取部分資料，重做整個流程，各 42 次：

| 使用的資料 | No-Rule | 規則衝突 | 答對率（Standard Voting） |
|---:|---:|---:|---:|
| 1,296 筆（10%） | 1.16% | 40.8% | 88.7% |
| 3,240 筆（25%） | 0.62% | 33.1% | 92.2% |
| 6,480 筆（50%） | 0.48% | 26.2% | 94.8% |
| 9,720 筆（75%） | 0.41% | 21.6% | 95.9% |
| **12,960 筆（全部）** | **0.35%** | **19.0%** | **96.9%** |

對 No-Rule 而言資料量已經足夠：從 9,720 筆增加到 12,960 筆，只再降 0.07 個百分點，答對率增加 1.0 個百分點。Nursery 的 12,960 筆已經是 8 個特徵的全部組合，所以這個資料集無法再增加新的資料。

## 可以保證與不能保證的事

- 每次分割都檢查過：沒有任何一筆同時在兩個 Client，也沒有任何一筆同時用於訓練與測試。
- Nursery 的 12,960 筆特徵組合全部不同（涵蓋所有可能的組合，每種一筆），因此不會有內容相同的資料出現在兩個 Client。
- 類別不平均：`recommend` 只有 2 筆，`very_recom` 只有 328 筆。答對率主要反映三個大類別。
- 這是單一資料集的結果，不能直接推論到其他資料。

## 票數的算法

投票時，每條規則的支持筆數由**產生它的 Client** 計算，並與規則一起上傳。Standard Voting 只需要上傳筆數；Global Strength 與兩種 Population 方法要排除重複，還需要上傳支持資料的匿名編號。若改成所有 Clients 都回報票數，Standard Voting 為 96.3%，No-Rule 與衝突比例不變。

## 重現

```bash
python -m experiments.closure_20261223.teacher_global --out docs/research/closure_20261223/meeting/global_model
```

上面的指令約 30 秒，產生正式結果。各步驟的示範數據由 `python -m experiments.closure_20261223.teacher_walkthrough --out <同一資料夾>` 產生，約 7 秒，存成 `global_model/walkthrough_seed1.json` 與 `global_model/stage_counts.csv`。

每次的結果在 `global_model/per_seed.csv`，平均在 `global_model/summary.csv`。兩個結果表（不含「所有 Client 都回報票數」的 96.3%）與 2026-12-21 的執行結果逐次相同（42/42）；加上 `--old <12/21 的 RESULTS_per_seed.csv>` 會自動核對。
