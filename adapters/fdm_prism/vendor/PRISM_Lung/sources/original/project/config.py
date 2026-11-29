"""Reproducible experiment configuration (Python 3.11+)."""
from dataclasses import dataclass
from pathlib import Path
from numbers import Integral
from numbers import Real
import math

@dataclass(frozen=True)
class Config:
    """Explicit CSV/schema settings; dataset is an experiment name only."""
    dataset: str = "breast_cancer"
    csv_path: Path | None = None
    target_column: str = "target"
    drop_columns: tuple[str, ...] = ()
    clients: int = 3
    bins: int = 4
    seed: int = 42
    test_size: float = 0.2
    stratify: bool = False
    data_dir: Path = Path(__file__).parent / "data"  # Legacy field; does not select the CSV.
    output_dir: Path = Path(__file__).parent / "results"
    min_coverage: int = 1
    prism_backend: str = "custom"
    github_min_coverage: int = 10
    github_min_prob: float = 0.75

    def __post_init__(self):
        if isinstance(self.min_coverage, bool) or not isinstance(self.min_coverage, Integral) or self.min_coverage < 1:
            raise ValueError("MIN_COVERAGE must be a positive integer")
        if self.prism_backend not in ('custom', 'github'):
            raise ValueError('PRISM_BACKEND must be custom or github')
        if isinstance(self.github_min_coverage, bool) or not isinstance(self.github_min_coverage, Integral) or self.github_min_coverage < 1:
            raise ValueError('GITHUB_MIN_COVERAGE must be a positive integer')
        if isinstance(self.github_min_prob, bool) or not isinstance(self.github_min_prob, Real) or not math.isfinite(self.github_min_prob) or not 0 < self.github_min_prob <= 1:
            raise ValueError('GITHUB_MIN_PROB must be finite and in (0, 1]')
