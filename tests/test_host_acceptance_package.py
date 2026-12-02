"""Integration test for the portable host acceptance ZIP and checksum."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def test_host_acceptance_packager_emits_complete_zip_and_sha256(tmp_path):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "package"
    result = subprocess.run(
        [sys.executable, str(root / "scripts/package_host_acceptance.py"),
         "--output-dir", str(output)],
        cwd=root, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, check=False,
    )
    assert result.returncode == 0, result.stdout
    manifest_path = next(output.glob("*.manifest.json"))
    metadata = json.loads(manifest_path.read_text(encoding="utf-8"))
    archive = output / metadata["archive"]
    checksum = output / (metadata["archive"] + ".sha256")
    assert archive.is_file()
    assert checksum.is_file()
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert actual == metadata["sha256"]
    assert checksum.read_text(encoding="utf-8").split()[0] == actual
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
    prefix = "EUV-host-acceptance/"
    for required in (
        "scripts/validate_workbench.py",
        "scripts/run_host_acceptance.ps1",
        "scripts/run_host_acceptance.sh",
        "scripts/audit_scenario_evidence.py",
        "requirements-host-acceptance.txt",
        "docs/host-acceptance-package-README.md",
    ):
        assert prefix + required in names
    assert metadata["file_count"] == len(metadata["files"])
