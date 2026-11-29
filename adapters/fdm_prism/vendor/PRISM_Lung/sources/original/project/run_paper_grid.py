"""Edit the settings below, then click Run Python File in VS Code."""
import os
# Process workers provide parallelism; avoid additional nested BLAS threads.
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
from grid_experiment import run_grid

# ==================== 在 VS Code 修改設定 ====================
# name 是實驗名稱；三個 CSV 設定必須符合實際檔案，不自動猜測。
# CSV_PATH 相對於正式專案根目錄；TARGET_COLUMN 是實際 CSV 標籤欄名。
# DROP_COLUMNS: Breast Cancer 排除 id；Parkinsons 排除 name；其餘目前為 ()。
# ("id",) 是單欄 tuple，() 表示不排除。更換 CSV 後請重新核對欄名。
DATASETS = [
    {'name': 'breast_cancer', 'CSV_PATH': 'data/breast_cancer.csv', 'TARGET_COLUMN': 'target', 'DROP_COLUMNS': ('id',)},
    {'name': 'cleveland', 'CSV_PATH': 'data/cleveland.csv', 'TARGET_COLUMN': 'target', 'DROP_COLUMNS': ()},
    {'name': 'ckd', 'CSV_PATH': 'data/ckd.csv', 'TARGET_COLUMN': 'target', 'DROP_COLUMNS': ()},
    {'name': 'parkinsons', 'CSV_PATH': 'data/parkinsons.csv', 'TARGET_COLUMN': 'target', 'DROP_COLUMNS': ('name',)},
    {'name': 'pima', 'CSV_PATH': 'data/pima.csv', 'TARGET_COLUMN': 'target', 'DROP_COLUMNS': ()},
]
CLIENT_VALUES = [2, 3, 4, 5]
BIN_VALUES = [2, 3, 4, 5, 6, 7]
PRISM_BACKEND = "github"  # "custom" / "github"；GitHub 對照，未確認為作者實作。
GITHUB_MIN_COVERAGE = 10  # 僅 github。
GITHUB_MIN_PROB = 0.75  # 僅 github；custom 固定要求純規則。
MIN_COVERAGE = 1  # 僅 custom； 候選條件正例數門檻；可分別設 1、10，建立獨立完整網格。
SEEDS = [38, 39, 40, 41, 42]  # 本專案選定；尚未確認為作者 seeds。
TEST_SIZE = 0.20
STRATIFY = False
WORKERS = 4
OUTPUT_DIR = None  # None：建立新的 results/paper_grid_<backend及有效參數>_<台北時間戳>/。
RESUME = False  # 中斷後設 True 並填原 OUTPUT_DIR；會核對資料、程式、參數、版本及結果雜湊。
# =============================================================


def main():
    specs = [{'name': s['name'], 'csv_path': s['CSV_PATH'],
              'target_column': s['TARGET_COLUMN'], 'drop_columns': s['DROP_COLUMNS']}
             for s in DATASETS]
    return run_grid(specs, CLIENT_VALUES, BIN_VALUES, SEEDS, TEST_SIZE,
                    STRATIFY, WORKERS, OUTPUT_DIR, resume=RESUME, min_coverage=MIN_COVERAGE,
                    prism_backend=PRISM_BACKEND, github_min_coverage=GITHUB_MIN_COVERAGE,
                    github_min_prob=GITHUB_MIN_PROB)


if __name__ == '__main__':
    main()
