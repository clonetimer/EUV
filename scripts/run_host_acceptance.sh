#!/usr/bin/env bash
set -euo pipefail
OUTPUT_DIR="${1:-artifacts/local-validation}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
echo "EUV Workbench host acceptance"
echo "Repository: $REPO_ROOT"
python3 --version
if command -v node >/dev/null 2>&1; then node --version; else echo "Node.js is not installed; validator will record this as a failed JavaScript check."; fi
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements-host-acceptance.txt
python3 scripts/validate_workbench.py --output-dir "$OUTPUT_DIR"
