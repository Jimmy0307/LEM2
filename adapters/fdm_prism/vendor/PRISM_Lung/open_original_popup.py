"""Run the recovered simplified heatmap popup; defaults to synthetic data."""
from pathlib import Path
import argparse
import os
import sys

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "sources/original"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=SOURCE / "examples/popup/train_80")
    parser.add_argument("--dataset", default="synthetic_demo")
    parser.add_argument("--clients", type=int, default=2)
    parser.add_argument("--bins", type=int, default=2)
    parser.add_argument("--preview", type=Path, help="Save a PNG/SVG without starting Tk")
    args = parser.parse_args()
    directory = args.results.expanduser().resolve()
    preview = args.preview.expanduser().resolve() if args.preview else None
    if not directory.is_dir():
        parser.error(f"Results directory does not exist: {directory}")
    if preview:
        import matplotlib
        matplotlib.use("Agg")
    sys.path.insert(0, str(SOURCE / "Custom_Conflict_Popup_v3"))
    # Legacy per-client index files contain paths relative to the results folder.
    previous = Path.cwd()
    try:
        os.chdir(directory)
        from simple_view import Presentation, launch
        if preview:
            from matplotlib.figure import Figure
            model = Presentation(args.dataset, args.clients, args.bins)
            model.load(directory)
            figure = Figure(figsize=(11, 8))
            model.render(figure)
            figure.savefig(preview, dpi=150)
        else:
            launch(directory, dataset=args.dataset, clients=args.clients, bins=args.bins,
                   show_attribute_scope_note=False)
    finally:
        os.chdir(previous)

if __name__ == "__main__":
    main()
