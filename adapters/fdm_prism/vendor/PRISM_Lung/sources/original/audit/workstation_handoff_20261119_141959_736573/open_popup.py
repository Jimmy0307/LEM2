from pathlib import Path
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE/'viewer'),str(ROOT/'Custom_Conflict_Popup_v3')]
from he_view import launch
if __name__=='__main__':
 launch(HERE/'merged/views',dataset='diabetic_retinopathy',clients=10,bins=7,show_attribute_scope_note=False)
