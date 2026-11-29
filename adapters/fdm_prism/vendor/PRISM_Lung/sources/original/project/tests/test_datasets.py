"""Behavior checks for explicit CSV settings and entrypoint integration."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from datasets import load_dataset
import run_experiment


class CSVInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="prism-csv-test-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.csv = self.folder / "custom-file.csv"
        self.csv.write_text("id,name,measure,diagnosis\n1,Alice,1,M\n2,Bob,2,B\n")

    def load(self, name="custom-experiment", path=None, target="diagnosis", drop=("id", "name")):
        return load_dataset(name, self.folder / "unused-data-dir", path or self.csv, target, drop)

    def test_names_do_not_select_schema_or_labels(self):
        for name in ("breast_cancer", "cleveland", "ckd", "parkinsons", "pima", "future-csv"):
            with self.subTest(name=name):
                X, y, info = self.load(name)
                self.assertEqual(X.columns.tolist(), ["measure"])
                self.assertEqual(y.tolist(), ["M", "B"])
                self.assertEqual(info["source"], str(self.csv.resolve()))
                self.assertEqual(info["target_column"], "diagnosis")
                self.assertEqual(info["excluded_columns"], ["id", "name"])
                self.assertNotIn("diagnosis", X)

    def test_path_change_reads_different_csv(self):
        other = self.folder / "another-file.csv"
        other.write_text("id,name,measure,diagnosis\n3,Carol,100,positive\n4,Dan,200,negative\n")
        X, y, info = self.load(path=other)
        self.assertEqual(X.measure.tolist(), [100, 200])
        self.assertEqual(y.tolist(), ["positive", "negative"])
        self.assertNotEqual(info["sha256"], self.load()[2]["sha256"])

    def test_no_automatic_identifier_exclusions(self):
        X, _, _ = self.load(drop=())
        self.assertEqual(X.columns.tolist(), ["id", "name", "measure"])
        X, _, _ = self.load(drop=("name",))
        self.assertEqual(X.columns.tolist(), ["id", "measure"])

    def test_numeric_multiclass_labels_are_not_binarized(self):
        self.csv.write_text("value,num\n10,0\n11,1\n12,2\n13,3\n14,4\n")
        _, y, _ = self.load(name="cleveland", target="num", drop=())
        self.assertEqual(y.tolist(), ["0", "1", "2", "3", "4"])

    def test_missing_path_has_resolved_absolute_path_and_no_fallback(self):
        absent = self.folder / "absent.csv"
        relative = os.path.relpath(absent, PROJECT)
        with self.assertRaises(FileNotFoundError) as caught:
            self.load(path=relative)
        self.assertIn(str(absent.resolve()), str(caught.exception))
        with self.assertRaisesRegex(ValueError, "CSV_PATH.*explicitly"):
            load_dataset("ckd", PROJECT / "data")

    def test_invalid_target_and_drop_columns(self):
        with self.assertRaises(ValueError) as caught:
            self.load(target="target")
        self.assertIn("target", str(caught.exception))
        self.assertIn("diagnosis", str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            self.load(drop=("not-a-column", "another-missing"))
        self.assertIn("not-a-column", str(caught.exception))
        self.assertIn("another-missing", str(caught.exception))
        with self.assertRaisesRegex(ValueError, "cannot include TARGET_COLUMN"):
            self.load(drop=("diagnosis",))
        with self.assertRaisesRegex(ValueError, "No feature columns"):
            self.load(drop=("id", "name", "measure"))
        with self.assertRaisesRegex(ValueError, "sequence"):
            self.load(drop="id")
        self.csv.write_text("diagnosis\nM\nB\n")
        with self.assertRaisesRegex(ValueError, "No feature columns"):
            self.load(drop=())

    def test_no_automatic_target_aliases(self):
        for alias in ("classification", "status", "Outcome", "class", "num"):
            with self.subTest(alias=alias):
                self.csv.write_text(f"feature,{alias}\n1,a\n2,b\n")
                with self.assertRaisesRegex(ValueError, "Target column 'target' missing"):
                    self.load(target="target", drop=())
                self.assertEqual(self.load(target=alias, drop=())[1].tolist(), ["a", "b"])

    def test_complete_cases_types_and_excluded_missing_values(self):
        self.csv.write_text(
            "id,value,category,label\n"
            "?,1, normal ,a\n2,2,abnormal,b\n3,?,normal,a\n"
            "4, ,normal,a\n5,NA,normal,b\n6,6, ? ,b\n7,7,normal,\n"
        )
        for name in ("ckd", "breast_cancer"):
            with self.subTest(name=name):
                X, y, info = self.load(name=name, target="label", drop=("id",))
                self.assertEqual(X.value.tolist(), [1, 2])
                self.assertEqual(X.category.tolist(), ["normal", "abnormal"])
                self.assertEqual(y.tolist(), ["a", "b"])
                self.assertEqual(info["dropped_missing"], 5)
                self.assertEqual(X.index.tolist(), [0, 1])

    def test_relative_paths_ignore_working_directory(self):
        relative = os.path.relpath(self.csv, PROJECT)
        previous = Path.cwd()
        try:
            for cwd in (PROJECT, self.folder):
                os.chdir(cwd)
                self.assertEqual(self.load(path=relative)[2]["source"], str(self.csv.resolve()))
        finally:
            os.chdir(previous)

    def test_launcher_multi_seed_and_cli_from_other_directory(self):
        self.csv.write_text("id,measure,diagnosis\n" + "".join(
            f"{i},{i % 2},{'case' if i % 2 else 'control'}\n" for i in range(40)))
        settings = dict(PRISM_BACKEND="custom", DATASET="my-study", CSV_PATH=str(self.csv), TARGET_COLUMN="diagnosis",
                        DROP_COLUMNS=("id",), CLIENTS=5, BINS=3, SEEDS=[0, 42],
                        TEST_SIZE=0.2, STRATIFY=False,
                        __file__=str(self.folder / "run_experiment.py"))
        with patch.multiple(run_experiment, **settings), contextlib.redirect_stdout(io.StringIO()):
            batch = run_experiment.main()
        for seed in (0, 42):
            out = batch / f"my-study_c5_k3_seed{seed}_strat0_custom_mincov1"
            result = json.loads((out / "metrics.json").read_text())
            self.assertEqual(result["config"]["seed"], seed)
            self.assertEqual(result["provenance"]["feature_names"], ["measure"])
            self.assertEqual(result["client_sizes"], [7, 7, 6, 6, 6])
            for filename in ("bins.json", "rules.json", "rules.txt", "predictions.csv"):
                self.assertTrue((out / filename).is_file())
        cli_out = self.folder / "cli-output"
        proc = subprocess.run([
            sys.executable, str(PROJECT / "main.py"), "--dataset", "unlisted-study",
            "--csv", os.path.relpath(self.csv, PROJECT), "--target", "diagnosis",
            "--drop-columns", "id", "--output", str(cli_out)
        ], cwd=self.folder, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((cli_out / "metrics.json").read_text())["config"]["dataset"],
                         "unlisted-study")


if __name__ == "__main__":
    unittest.main()
