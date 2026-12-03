# EUV Workbench Host Acceptance Package

This package contains the EUV repository source, the Workbench regression suite, a shared validator, and Windows/Linux entrypoints.

## Windows

Open PowerShell in the extracted `EUV-host-acceptance` directory and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\run_host_acceptance.ps1
```

## Linux

From the extracted `EUV-host-acceptance` directory run:

```bash
chmod +x scripts/run_host_acceptance.sh
./scripts/run_host_acceptance.sh
```

Both entrypoints install dependencies from `requirements-host-acceptance.txt`, run the same 16 Workbench regression modules, check inline JavaScript syntax with Node.js, and write timestamped `.log` and `.json` evidence to `artifacts/local-validation/`.

Node.js is required. A missing Node.js installation is reported as a failed validation, not silently skipped.

## Verify package integrity

Use the adjacent `.zip.sha256` file to verify the archive before extraction. Keep the JSON manifest with the acceptance evidence; it records the source commit and archive file list.

## Evidence interpretation

A successful result establishes that the packaged Workbench regression suite and JavaScript syntax check passed in the recorded host environment. It does not replace Windows/Linux GUI operation, full 12-scenario physical-effect acceptance, independent EUV metrology validation, or a release review.
## Scenario evidence matrix

The validation run also creates `artifacts/local-validation/scenario-evidence/scenario-evidence-matrix.csv` and `.json`. The matrix distinguishes baseline scenarios with native acceptance predicates, mapped fault-effect evidence, conditional observability, and mandatory physics review. It is a static coverage audit; it does not claim that all scenarios were physically validated.
