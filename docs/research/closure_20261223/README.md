# Federated LEM2 研究結案（2026-12-23）

見教授用 [global model 報告](meeting/0_GLOBAL_MODEL_REPORT.md)（單一資料集，直接 80/20）與[有預先訓練的 60/20/20 版](meeting/0B_PRETRAINED_60_20_20_REPORT.md)；多資料集的補充資料在 [meeting/](meeting/1_PROFESSOR_SUMMARY.md)；完整結果看 [07](07_FINAL_RESULTS.md)；審查看 [11](11_ACADEMIC_REVIEW.md)；驗收狀態看 [13](13_ACCEPTANCE_DECISION_RECORD.md)。

| 位置 | 內容 |
|---|---|
| `01`–`10` | 研究文件（已依審查更正） |
| `11`–`14` | 學術審查、貢獻定位、驗收決策紀錄、下一步決策 |
| `meeting/` | 教授摘要、簡報內容、十個問答、決策表 |
| `figures/` | 圖 1–12，SVG 與 PNG |
| `data/T*.csv`、`ALL_TABLES.xlsx` | 彙整表（`T35`–`T40` 只有 CSV） |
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
python -m experiments.closure_20261223.academic_tables --data $D/data --out $D/figures

# 從頭重跑（7 個 workers 約 30 分鐘，可中斷續跑）
export LEM2_CLOSURE_RAW=<放原始資料的資料夾>
python -m experiments.closure_20261223.data --fetch
python -m experiments.closure_20261223.run --out <輸出資料夾> --seeds confirm --workers 7
python -m experiments.closure_20261223.analyze --runs <輸出資料夾>/confirm/<code hash> --out $D/data
python -m experiments.closure_20261223.partial_audit --data $D/data --workers 6
python -m experiments.closure_20261223.analyze --out $D/data
python -m experiments.closure_20261223.academic_audit --data $D/data --workers 6
```

圖中的中文字型使用 Microsoft JhengHei；其他系統需安裝中文字型。
