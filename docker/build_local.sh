#!/usr/bin/env bash
# Build the v2 image from the committed HEAD of this repository (clean tree required) without pushing.
set -euo pipefail
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cd "$ROOT"
if [ -n "$(git status --porcelain -- fedrs roughset experiments teacher_demo tests docker requirements*.txt)" ]; then
  echo "uncommitted changes in image paths; commit first so the image maps to one commit" >&2; exit 1
fi
COMMIT="$(git rev-parse HEAD)"
TAG="${1:-lem2:v2-${COMMIT:0:8}}"
CTX="$(mktemp -d)"
trap 'rm -rf "$CTX"' EXIT
git archive --format=tar.gz -o "$CTX/lem2_src.tar.gz" "$COMMIT" fedrs roughset experiments teacher_demo tests docker \
  $(git ls-files 'requirements*.txt') \
  docs/research/teacher_dashboard/data/TEACHER_DATASET_MASTER_20261114.csv \
  docs/research/redesign_20261116/data/CONFIRMATORY_SOURCE_REGISTRY.csv
echo "$COMMIT" > "$CTX/LEM2_COMMIT"
cp docker/Dockerfile.local "$CTX/Dockerfile"
docker build -t "$TAG" "$CTX"
echo "built $TAG from $COMMIT"
