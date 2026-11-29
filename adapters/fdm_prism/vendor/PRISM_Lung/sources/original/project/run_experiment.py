"""Edit settings, then run one complete experiment for each seed."""

from pathlib import Path
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import pandas as pd


from config import Config
from main import run
from backends import backend_tag

# "breast_cancer" → "data/breast_cancer.csv"
# "cleveland"     → "data/cleveland.csv"          
# "ckd"           → "data/ckd.csv"                
# "parkinsons"    → "data/parkinsons.csv"
# "pima"         → "data/pima.csv"
#drop 
# Breast Cancer → ("id",)
# Cleveland     → ()
# CKD           → ()
# Parkinsons    → ("name",)
# Pima          → ()

# ==================== 在這裡修改參數 ====================
DATASET = "cleveland"  # 實驗名稱，用於輸出資料夾；可自訂，不決定載入方式。
CSV_PATH = "data/cleveland.csv"  # 有標題列的 CSV 路徑；相對路徑以專案目錄為基準，也可填絕對路徑。
TARGET_COLUMN = "target"  # 實際 CSV 中的標籤欄名，不自動猜測或改名.


# 不作為特徵的欄位，須符合實際 CSV；("id",) 是單欄 tuple，() 表示不排除。
# 例如 CSV 有 name 識別欄時，明確設為 ("name",)；不會依 DATASET 自動排除。

DROP_COLUMNS = ()

CLIENTS = 5
BINS = 7
PRISM_BACKEND = "github"  # "custom" / "github"；GitHub 對照版本。
GITHUB_MIN_COVERAGE = 10  # 僅供 github backend 使用。
GITHUB_MIN_PROB = 0.75  # 僅供 github backend；不改 custom 的 100% purity。
MIN_COVERAGE = 1  # 僅供 custom backend； 候選條件在剩餘 conjunction 中須涵蓋的目標類別正例數；比較時可改為 10。
SEEDS = [38, 39, 40, 41, 42]
TEST_SIZE = 0.20
STRATIFY = False
OUTPUT_DIR = None  # None 自動建立含 backend、有效參數與時間戳的新目錄；指定時必須是新目錄。
# =======================================================


def main():
    """Run every seed in a new batch; summarize metrics with sample SD (ddof=1)."""
    if not SEEDS:
        raise ValueError("SEEDS 不可以是空清單")

    project_dir = Path(__file__).resolve().parent

    # 共用設定；每輪透過 replace 更換 seed 與 output_dir。
    base_config = Config(
        dataset=DATASET,
        csv_path=(project_dir / CSV_PATH) if CSV_PATH else None,
        target_column=TARGET_COLUMN,
        drop_columns=DROP_COLUMNS,
        clients=CLIENTS,
        bins=BINS,
        min_coverage=MIN_COVERAGE,
        prism_backend=PRISM_BACKEND,
        github_min_coverage=GITHUB_MIN_COVERAGE,
        github_min_prob=GITHUB_MIN_PROB,
        seed=SEEDS[0],
        test_size=TEST_SIZE,
        stratify=STRATIFY,
        data_dir=project_dir / "data",
        output_dir=project_dir / "results",
    )

    tag = backend_tag(base_config)
    stamp = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d_%H%M%S_%f")
    batch = (project_dir / "results" / f"{DATASET}_c{CLIENTS}_k{BINS}_{tag}_{stamp}"
             if OUTPUT_DIR is None else project_dir / Path(OUTPUT_DIR).expanduser()).resolve()
    print(f"Full output path: {batch}", flush=True)
    batch.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in SEEDS:
        output_dir = batch / f"{DATASET}_c{CLIENTS}_k{BINS}_seed{seed}_strat{int(STRATIFY)}_{tag}"
        config = replace(base_config, seed=seed, output_dir=output_dir)
        print(f"\n========== Seed {seed} | {tag} ==========", flush=True)
        result = run(config)
        rows.append({"dataset": DATASET, "clients": CLIENTS, "bins": BINS,
            "min_coverage": MIN_COVERAGE, "seed": seed, "prism_backend": PRISM_BACKEND,
            "github_min_coverage": GITHUB_MIN_COVERAGE, "github_min_prob": GITHUB_MIN_PROB,
            "source_commit": result["backend"]["source"].get("commit"),
            "source_sha256": result["backend"]["source"].get("source_sha256", result["backend"]["source"].get("sha256")),
            "mean_conditions_status": result["mean_conditions_status"],
            **{key: result[key] for key in ("balanced_accuracy", "accuracy", "coverage", "number_of_rules", "mean_conditions_per_rule")},
            "labels": json.dumps(result["labels"]), "confusion_matrix": json.dumps(result["confusion_matrix"]),
            "output_dir": str(output_dir)})
        print(f"Results saved to: {output_dir}", flush=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(batch / "runs.csv", index=False, float_format="%.12f")
    summary = pd.DataFrame([{"metric": key, "n_seeds": len(frame), "n_defined": int(frame[key].count()),
        "missing_policy": "undefined for zero rules; average over defined seeds only" if key == "mean_conditions_per_rule" else "all seeds",
        "mean": frame[key].mean(), "sample_sd_ddof1": frame[key].std(ddof=1)}
        for key in ("balanced_accuracy", "accuracy", "coverage", "number_of_rules", "mean_conditions_per_rule")])
    summary.to_csv(batch / "summary.csv", index=False, float_format="%.12f")
    print("\n=== Across Seeds (sample SD: ddof=1) ===")
    print(summary.to_string(index=False))
    return batch


if __name__ == "__main__":
    main()
