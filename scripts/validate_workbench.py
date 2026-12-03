#!/usr/bin/env python3
"""Run the EUV workbench regression suite locally and emit auditable logs."""
from __future__ import annotations
import argparse
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

TESTS = [
    "tests/test_workbench_topology.py",
    "tests/test_workbench_catalog.py",
    "tests/test_workbench_scenarios.py",
    "tests/test_workbench_worker.py",
    "tests/test_workbench_ui.py",
    "tests/test_workbench_replay.py",
    "tests/test_workbench_fault_effects.py",
    "tests/test_workbench_fault_experiments.py",
    "tests/test_workbench_fault_batch1.py",
    "tests/test_workbench_fault_batch2.py",
    "tests/test_workbench_fault_batch3.py",
    "tests/test_workbench_fault_batch4.py",
    "tests/test_workbench_fault_multiseed.py",
    "tests/test_workbench_experiment_api.py",
    "tests/test_workbench_server.py",
    "tests/test_archiver_quality.py",
    "tests/test_scenario_evidence_audit.py",
    "tests/test_host_acceptance_package.py",
]

_SPAWN_IMPORT_ROOT: Path | None = None

def load_repository_package(root: Path) -> None:
    """Load EUV locally and expose an importable alias to multiprocessing spawn."""
    global _SPAWN_IMPORT_ROOT
    shim_root = Path(tempfile.mkdtemp(prefix="euv-spawn-import-"))
    shim_package = shim_root / "euv_sim"
    shim_package.mkdir()
    source_init = root / "__init__.py"
    shim_code = (
        "from pathlib import Path as _Path\n"
        f"__path__ = [{str(root)!r}]\n"
        f"exec(compile(_Path({str(source_init)!r}).read_text(encoding='utf-8'), "
        f"{str(source_init)!r}, 'exec'), globals())\n"
    )
    (shim_package / "__init__.py").write_text(shim_code, encoding="utf-8")
    _SPAWN_IMPORT_ROOT = shim_root
    sys.path.insert(0, str(shim_root))
    existing = os.environ.get("PYTHONPATH", "")
    os.environ["PYTHONPATH"] = str(shim_root) + (os.pathsep + existing if existing else "")
    spec = importlib.util.spec_from_file_location(
        "euv_sim", source_init, submodule_search_locations=[str(root)]
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load repository package from {root}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["euv_sim"] = module
    spec.loader.exec_module(module)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path,
                        default=Path("artifacts/local-validation"))
    parser.add_argument("--skip-js", action="store_true",
                        help="skip Node.js check; not suitable for release acceptance")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    output = args.output_dir if args.output_dir.is_absolute() else root / args.output_dir
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = output / f"workbench-validation-{stamp}.log"
    report_path = output / f"workbench-validation-{stamp}.json"
    log = io.StringIO()
    report = {
        "started_at_utc": stamp, "repository_root": str(root),
        "python": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "working_directory": str(Path.cwd()),
        "git_commit": None,
        "dependency_versions": {},
        "node_version": None,
        "tests": TESTS,
        "pytest_exit_code": None,
        "javascript_check": "skipped" if args.skip_js else "not_run",
        "javascript_exit_code": None,
        "scenario_audit_exit_code": None,
        "overall": "failed",
    }
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        print(f"EUV workbench validation: {stamp}")
        print(f"Repository: {root}")
        print(f"Python: {sys.version}")
        print(f"Platform: {platform.platform()}")
        try:
            git_result = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=root, text=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            if git_result.returncode == 0:
                report["git_commit"] = git_result.stdout.strip()
                print(f"Git commit: {report['git_commit']}")
            load_repository_package(root)
            import pytest
            report["dependency_versions"]["pytest"] = pytest.__version__
            for package_name, import_name in [
                ("numpy", "numpy"), ("scipy", "scipy"), ("h5py", "h5py"),
                ("PyYAML", "yaml"), ("pydantic", "pydantic"),
                ("matplotlib", "matplotlib"),
            ]:
                try:
                    package = __import__(import_name)
                    report["dependency_versions"][package_name] = getattr(package, "__version__", "unknown")
                except Exception as exc:
                    report["dependency_versions"][package_name] = f"unavailable: {exc}"
            print("\n=== Python regression suite ===")
            pytest_code = int(pytest.main(["-q", *TESTS]))
        except Exception:
            traceback.print_exc()
            pytest_code = 2
        report["pytest_exit_code"] = pytest_code

        print("\n=== 12-scenario evidence matrix ===")
        audit_result = subprocess.run(
            [sys.executable, str(root / "scripts/audit_scenario_evidence.py"),
             "--output-dir", str(output / "scenario-evidence")],
            cwd=root, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, check=False,
        )
        print(audit_result.stdout)
        report["scenario_audit_exit_code"] = int(audit_result.returncode)

        js_code = 0
        if not args.skip_js:
            node = shutil.which("node")
            if node is None:
                print("\nERROR: Node.js is required for JavaScript syntax validation.")
                report["javascript_check"] = "node_missing"
                js_code = 2
            else:
                version_result = subprocess.run(
                    [node, "--version"], text=True, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, check=False,
                )
                report["node_version"] = version_result.stdout.strip()
                print(f"Node.js: {report['node_version']}")
                html = (root / "workbench/static/index.html").read_text(encoding="utf-8")
                scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
                if not scripts:
                    print("\nERROR: no inline workbench script found.")
                    report["javascript_check"] = "no_inline_script"
                    js_code = 2
                else:
                    with tempfile.TemporaryDirectory(prefix="euv-js-check-") as temp:
                        js_path = Path(temp) / "workbench.js"
                        js_path.write_text("\n".join(scripts), encoding="utf-8")
                        print("\n=== JavaScript syntax check ===")
                        result = subprocess.run(
                            [node, "--check", str(js_path)], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            check=False,
                        )
                        print(result.stdout)
                        js_code = int(result.returncode)
                        report["javascript_check"] = "passed" if js_code == 0 else "failed"
            report["javascript_exit_code"] = js_code

    text = log.getvalue()
    print(text, end="")
    report["finished_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    report["overall"] = (
        "passed" if report["pytest_exit_code"] == 0
        and report["scenario_audit_exit_code"] == 0
        and (args.skip_js or report["javascript_exit_code"] == 0) else "failed"
    )
    log_path.write_text(text, encoding="utf-8")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nValidation log: {log_path}")
    print(f"Validation report: {report_path}")
    print(f"Overall: {report['overall']}")
    return 0 if report["overall"] == "passed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
