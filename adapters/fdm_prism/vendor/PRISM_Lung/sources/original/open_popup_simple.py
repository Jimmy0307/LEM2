"""VS Code: choose project/.venv and Run Python File. Reads saved baseline only."""
from pathlib import Path
import sys
sys.dont_write_bytecode=True
PROJECT_ROOT=Path(__file__).resolve().parent
# ================= VS Code display settings =================
RESULTS_ROOT=PROJECT_ROOT/'audit/pima_binning_full_grid_20261112_125102_600555/views'
TRAIN_PERCENT=80
DATASET='pima'
CLIENTS=10
BINS=7
SHOW_ATTRIBUTE_SCOPE_NOTE=False  # 隱藏範圍說明，保留平均箱數／CV 統計列。
# ============================================================
sys.path.insert(0,str(PROJECT_ROOT/'Custom_Conflict_Popup_v3'))
from simple_view import launch
if __name__=='__main__':
    launch(RESULTS_ROOT/f'train_{TRAIN_PERCENT}',dataset=DATASET,clients=CLIENTS,bins=BINS,
           show_attribute_scope_note=SHOW_ATTRIBUTE_SCOPE_NOTE)
