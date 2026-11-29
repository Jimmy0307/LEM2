"""Verify recovered first-party source hashes without accessing the source machine."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources/original"

def main():
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    failures = []
    for entry in manifest["files"]:
        path = SOURCE / entry["package_path"]
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            failures.append(entry["package_path"])
    if failures:
        raise SystemExit("Source verification failed: " + ", ".join(failures))
    print(f"PASS: {len(manifest['files'])} original source SHA-256 hashes")
    print("Third-party runtime intentionally absent; this does not test GitHub execution.")

if __name__ == "__main__":
    main()
