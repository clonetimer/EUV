# GitHub Actions Runner Blocker — 2026-12-02

## Scope

This record separates repository test failures from failures that occur before a job exposes any step-level evidence. It does not claim a root cause that the available GitHub evidence cannot establish.

## Evidence

| Run | Workflow | Runner | Result | Job/step evidence |
|---|---|---|---|---|
| #804 / 46887456840 | EUV workbench tests | ubuntu-latest | failure | Job completed as failure; steps unavailable; job log endpoint returned BlobNotFound |
| #808 / 46890267159 | EUV workbench tests | ubuntu-latest | failure | Job completed as failure; steps unavailable; job log endpoint returned BlobNotFound |
| #1 / 46892048530 | EUV runner diagnostic | ubuntu-latest | failure | Minimal echo-only job; steps unavailable; job log endpoint returned BlobNotFound |
| #812 / 46896093601 | EUV runner diagnostic | ubuntu-22.04 and ubuntu-24.04 | both failed | Both matrix jobs failed without step records; both job log endpoints returned BlobNotFound |
| #812 / 46896093539 | EUV workbench tests | ubuntu-latest | failure | Job completed as failure; steps unavailable; job log endpoint returned BlobNotFound |

The independent diagnostic workflow contains no repository checkout, Python dependency installation, simulation import, or test execution. Its two Ubuntu LTS matrix jobs failed in the same no-step/no-log pattern as the workbench workflow.

## Current conclusion

- The available evidence does **not** identify a Python test failure, JavaScript syntax failure, or EUV simulation defect in these runs because none of the relevant steps is exposed as having started.
- The evidence strongly localizes the blocker before normal job-step execution, but it does **not** distinguish among repository Actions policy, organization/account policy or billing, runner provisioning, GitHub Actions service-side execution, or log-storage/connector retrieval failure.
- Do not label the current head CI as passed.
- The last known successful full workbench CI remains Run #790 on an earlier commit. It is not validation of the current head.

## Owner-side recovery checklist

1. In repository Settings → Actions → General, confirm Actions are enabled and the permitted actions policy allows the configured actions.
2. Check organization-level Actions policies and runner-group access for this repository.
3. Check account/organization billing, spending limits, and Actions usage restrictions.
4. Check GitHub Status for Actions/hosted-runner incidents around the run timestamps.
5. Open each run in the GitHub web UI and inspect the run summary/annotations; the API connector currently cannot retrieve job steps or logs.
6. If hosted runners remain unavailable, use an approved self-hosted runner or local reproducible test environment, and retain the full command output as evidence.

## Release gate

Do not merge or release on the basis of Run #790 alone. Resume the release gate only after the current head has a successful full workbench CI run, or an explicitly approved equivalent validation with complete logs and environment details, followed by the outstanding Windows/Linux and system-level experiment acceptance.

## Reproducible local fallback added

The repository now contains `scripts/validate_workbench.py`. It loads the repository root under the expected `euv_sim` package name, runs the same 16 Workbench regression test modules as CI, checks the inline JavaScript with Node.js, and writes timestamped `.log` and `.json` evidence under `artifacts/local-validation/`.

The GitHub workbench workflow now calls this shared script and uploads the validation evidence artifact even when tests fail (when the runner reaches the upload step). README documents the same command for Windows PowerShell and Linux shells.

Commands:

```bash
python -m pip install numpy scipy h5py pyyaml pydantic matplotlib pytest
python scripts/validate_workbench.py
```

`--skip-js` is available only for temporary diagnosis and is not acceptable as release-gate evidence.

This provides a reproducible local/approved-runner fallback. It does not itself mean the current head has passed: a complete log and JSON report from an actual execution must be reviewed and retained.

## Follow-up runs after shared validation runner change

| Run | Workflow | Result | Evidence availability |
|---|---|---|---|
| #822 / 46900703643 | EUV workbench tests using shared local validation script | failure | job has no step records; job log/step retrieval returns BlobNotFound |
| #8 / 46900703611 | runner diagnostic matrix (Ubuntu 22.04/24.04) | both failed | both jobs have no step records; job log/step retrieval returns BlobNotFound |

The workflow refactor and local fallback did not restore hosted execution. These new runs continue the same pre-step failure pattern. The local validation script has been committed but has not been executed in this session; its output is not yet evidence of a pass.

## Environment-manifest improvement and latest verification

`scripts/validate_workbench.py` now records OS/platform, machine architecture, working directory, Git commit, Python version, installed test dependency versions, Node.js version, and separate pytest/JavaScript exit codes in the JSON report. It also changes to the repository root before resolving relative output paths and running tests, so invocation from another directory is deterministic.

| Run | Workflow | Result | Evidence |
|---|---|---|---|
| #826 / 46901505662 | Workbench validation via shared script | failure | job step payload unavailable; no evidence that script started |
| #10 / 46901506329 | Ubuntu 22.04/24.04 runner matrix | Ubuntu 22.04 failed with no step records; Ubuntu 24.04 was still queued at the time of this check | no logs/step evidence available |

The current local validation script remains unexecuted in this session. The environment-manifest enhancement improves reproducibility but does not substitute for an actual test report.

## CI package build attempt for host acceptance

Current-head run #854 (`46905626800`) includes the new package-before-tests step and artifact upload, but the workbench job failed with no step records and no retrievable logs. The independent diagnostic run #23 (`46905627012`) also failed on both Ubuntu LTS jobs with no step records. The Actions artifact listing for both runs is empty.

Consequently, the package build step was not evidenced as having started, and no downloadable ZIP/SHA-256 artifact was produced by CI. The package scripts and workflow wiring are committed, but delivery remains blocked until a runner reaches the packaging step and the resulting artifact is visible.
| #856 / 46905928323 | Workbench package + validation workflow | failed; no job steps exposed; no artifacts |
| #24 / 46905928271 | Ubuntu 22.04/24.04 diagnostic | both failed; no job steps exposed; no artifacts |

These follow-up runs after the blocker-document update show the same pre-step failure pattern; the package artifact remains unavailable.
| #861 / 46906143496 | Workbench host-package build + validation | failed with no step records; no artifacts |
| #26 / 46906143338 | Ubuntu 22.04/24.04 runner diagnostic | both failed with no step records; no artifacts |

These are the latest checks after adding scenario audit generation and making the Windows/Linux launchers tolerate a missing Node.js installation long enough for the validator to record it. The hosted runner still does not expose any executed steps.

## Latest two-track increment

- Host package: added an integration test that runs the packager, verifies ZIP contents, recomputes SHA-256, and checks the manifest. Added this test to the unified host validator.
- Scenario evidence: the CSV/JSON matrix now links each SCN-001..012 row to concrete pytest function references discovered from test ASTs. The report explicitly labels references as traceability only, not proof that the tests executed.
- Fault statistics: previous increment retains unknown-quality and unusable counts separately; unknown-quality samples are not included in descriptive medians.
- Current-head CI after these changes: Workbench Run #873 (`46907996551`) failed without step records; diagnostic Run #32 (`46907996537`) failed on both Ubuntu images without step records. Artifact lists are empty; no ZIP has been produced.

## Latest current-head check after package-integrity and scenario traceability tests

| Run | Workflow | Result | Artifacts |
|---|---|---|---|
| #879 / 46908180025 | Workbench host package + 18-module validation | failed; no step records | none |
| #34 / 46908180051 | Ubuntu 22.04/24.04 runner diagnostic | both matrix jobs failed; no step records | none |

The host-package integration test and scenario-to-pytest traceability changes are committed, but current hosted runners still do not expose step execution. No ZIP/SHA-256 artifact is available from these runs.

## Runner recovery and first successful host acceptance build

On 2026-12-02 the hosted runners recovered. The independent Ubuntu 22.04/24.04 smoke matrix Run #38 (`46912527269`) passed both jobs.

Workbench Run #887 (`46912527242`) completed successfully on exact PR head `d9b9f99ebb687e674cbac4cd224e61fee961f1bb`:

- Host acceptance ZIP build: success.
- Host acceptance artifact upload: success.
- Dependency installation: success.
- Unified validator: success.
- Python regression suite: 128 passed in 54.10 seconds.
- 12-scenario evidence matrix: success; SCN-007 remains mandatory physics review and SCN-012 remains conditional observability review.
- Node.js inline script syntax check: success.
- Validation evidence artifact upload: success.

Artifacts:

- `euv-host-acceptance-46912527242` (artifact ID `15623395607`, 30-day retention).
- `euv-workbench-validation-46912527242` (artifact ID `15624375868`, 14-day retention).

The downloaded inner source ZIP contains 95 tracked files. Its SHA-256 matches the adjacent `.zip.sha256` and JSON manifest. Manifest commit matches the exact PR head. This is the first successful end-to-end CI build and Linux-hosted stage validation; it is not yet evidence of execution on the user's Windows machine.
