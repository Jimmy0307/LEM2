"""VS Code: select the project interpreter, then Run Python File."""
from pathlib import Path
import argparse
from federated_prism.experiments import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(Path(__file__).resolve().parent / "experiments/configs/smoke.json"))
    raise SystemExit(run(parser.parse_args().config))
