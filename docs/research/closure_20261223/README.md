# Federated LEM2 研究結案（2026-12-23）

先看 [09 會議簡報](09_TEACHER_MEETING_BRIEF.md) 或 [07 主要結果](07_FINAL_RESULTS.md)；驗收狀態在 [10](10_FINAL_ACCEPTANCE.md)。

| 位置 | 內容 |
|---|---|
| `01`–`10` | 研究文件 |
| `figures/` | 圖 1–11，SVG 與 PNG |
| `data/T*.csv`、`ALL_TABLES.xlsx` | 彙整表 |
| `data/RAW_*.csv.gz` | 每個 seed 的結果與逐筆稽核；所有表都由它重算 |
| `evidence/` | 執行紀錄、測試結果、檔案雜湊 |
| `experiments/closure_20261223/` | 程式（repo 根目錄下） |

## 重現

```bash
pip install -r requirements-lock.txt scipy matplotlib pyarrow psutil pytest pytest-xdist && pip install -e . --no-deps
D=docs/research/closure_20261223

# 只重建表格與圖（約 1 分鐘，不需原始資料）
python -m experiments.closure_20261223.analyze --out $D/data
python -m experiments.closure_20261223.figures --data $D/data --out $D/figures

# 從頭重跑（7 個 workers 約 30 分鐘，可中斷續跑）
export LEM2_CLOSURE_RAW=<放原始資料的資料夾>
python -m experiments.closure_20261223.data --fetch
python -m experiments.closure_20261223.run --out <輸出資料夾> --seeds confirm --workers 7
python -m experiments.closure_20261223.analyze --runs <輸出資料夾>/confirm/<code hash> --out $D/data
python -m experiments.closure_20261223.partial_audit --data $D/data --workers 6
python -m experiments.closure_20261223.analyze --out $D/data
```

圖中的中文字型使用 Microsoft JhengHei；其他系統需安裝中文字型。
