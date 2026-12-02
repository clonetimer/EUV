#!/usr/bin/env python3
"""Build a portable EUV host-acceptance source bundle and SHA-256 manifest."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

EXCLUDE_PARTS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache",
    "node_modules", "artifacts", ".mypy_cache", ".ruff_cache",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}

def tracked_files(root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False,
    )
    if result.returncode == 0:
        names = [item.decode("utf-8") for item in result.stdout.split(b"\0") if item]
        return [root / name for name in names if (root / name).is_file()]
    return [p for p in root.rglob("*") if p.is_file()]

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/host-acceptance"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = args.output_dir if args.output_dir.is_absolute() else root / args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    commit_result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    commit = commit_result.stdout.strip() if commit_result.returncode == 0 else "unknown"
    prefix = "EUV-host-acceptance-" + commit[:12]
    archive = out / (prefix + ".zip")
    manifest = out / (prefix + ".zip.sha256")
    included = []
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(tracked_files(root)):
            rel = path.relative_to(root)
            if any(part in EXCLUDE_PARTS for part in rel.parts) or path.suffix in EXCLUDE_SUFFIXES:
                continue
            if rel.as_posix().startswith("artifacts/"):
                continue
            arcname = ("EUV-host-acceptance/" + rel.as_posix())
            zf.write(path, arcname)
            included.append(rel.as_posix())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest.write_text(digest + "  " + archive.name + "\n", encoding="utf-8")
    metadata = {
        "repository": "clonetimer/EUV", "commit": commit,
        "archive": archive.name, "sha256": digest,
        "file_count": len(included), "files": included,
        "entrypoints": [
            "EUV-host-acceptance/scripts/run_host_acceptance.ps1",
            "EUV-host-acceptance/scripts/run_host_acceptance.sh",
        ],
    }
    (out / (prefix + ".manifest.json")).write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({"archive": str(archive), "sha256_file": str(manifest), "sha256": digest, "file_count": len(included), "commit": commit}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
