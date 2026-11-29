"""Portable demonstration of the original simple popup with synthetic saved tables."""
from pathlib import Path
import argparse,os,sys
ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'Custom_Conflict_Popup_v3'))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--results',type=Path,default=ROOT/'examples/popup/train_80')
    parser.add_argument('--preview',type=Path)
    args=parser.parse_args();directory=args.results.resolve()
    preview=args.preview.resolve() if args.preview else None
    os.chdir(directory)  # Original per-client evidence indices use relative filenames.
    from simple_view import Presentation,launch
    if preview:
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib.figure import Figure
        p=Presentation('synthetic_demo',2,2);p.load(directory)
        p.select('synthetic_demo',2,2,'target','A')
        fig=Figure(figsize=(11,8));p.render(fig);fig.savefig(preview,dpi=120)
    else:launch(directory,dataset='synthetic_demo',clients=2,bins=2,show_attribute_scope_note=False)
if __name__=='__main__':main()
