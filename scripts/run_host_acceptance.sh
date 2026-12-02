#!/usr/bin/env bash
set -euo pipefail
OUTPUT_DIR="${1:-artifacts/local-validation}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
echo "EUV Workbench host acceptance"
echo "Repository: $REPO_ROOT"
python3 --version
node --version
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements-host-acceptance.txt
python3 scripts/validate_workbench.py --output-dir "$OUTPUT_DIR"
