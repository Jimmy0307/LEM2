# 原始來源整合

[English](source-recovery.md) · [README](../README.zh-TW.md)

## 本次新增

使用者提供 `federated_prism_original_sources.zip`，SHA-256：
`8576870a78a258a9118b1cb538f5f1227964fc16df8e58633322a796e61dc0b0`。
77 個原包檔案完整保存在 `sources/original/`，manifest 列出的 52 個來源檔雜湊一致。
壓縮檔本身不提交；manifest 的絕對路徑是來源電腦的位置，不是目前 checkout。

| 位置 | 功能 |
| --- | --- |
| `sources/original/project/` | 原 custom PRISM、GitHub adapter、共用程式與歷史測試 |
| `sources/original/Custom_Conflict_Popup_v3/` | 原簡化彈窗與歷史進階模組 |
| `sources/original/audit/workstation_handoff_20261119_141959_736573/` | 獨立 HE viewer、部分前處理程式與設定 |
| `sources/original/examples/` | 三類別合成資料，不含真實病人資料 |
| `sources/original/evidence/`、`verification/` | 來源電腦保存的歷史證據 |
| `sources/original/manifest.json` | 檔案來源、指紋、第三方版本與缺件 |

## 啟動方式

```bash
python -m pip install -r requirements-popup.txt
python open_original_popup.py
python open_original_popup.py --results /path/to/train_80 --dataset pima --clients 10 --bins 7
python open_original_popup.py --preview /tmp/prism-preview.png
python -m unittest discover -v
python tools/verify_original_sources.py
```

VS Code 選取專案 Python 後，開啟 `open_original_popup.py`，按 **Run Python File**。
預設是兩個 seeds 的合成示範；可指定外部相容結果資料夾，讀取 `models.csv`、摘要、
Attribute 分箱、逐 Client 索引與 Target Coverage。缺資料維持缺失，不會因開啟彈窗就補訓練。
原生視窗需要對應 Python 的 Tk、中文字型及桌面／X forwarding。
簡化入口不顯示迴歸分析或等寬／等頻比較按鈕；歷史進階模組仍保留來源。

`open_popup_simple.py` 維持框架表格檢視器。獨立 HE viewer 僅保存原版來源與原路徑，
沒有自動遷移至新 runner。歷史程式與驗證腳本可能仍需原電腦的路徑；
目前 checkout 使用根目錄可攜入口與現有測試。

## 驗證與限制

本次檢查原 manifest 指紋、77 個檔案解壓前後一致性、custom／等寬／FIRST_MATCH 核心
與框架的位元組一致性、七項既有框架測試、三類別合成資料的 Attribute／Client／Local Accuracy，
以及離線熱力圖。機器可讀結果見 `source_recovery_validation.json`。
沒有重跑完整網格、真實資料或人工操作桌面視窗；歷史 JSON／log 不當作本次重新測試成功。

原 GitHub adapter 已找回，但框架 `github` 仍停用：缺少指定第三方執行本體，
不散布授權不明的第三方程式，也不宣稱已驗證兩 backend 等價。
本次不操作工作站訓練、不改既有實驗結果與原始檔案。
