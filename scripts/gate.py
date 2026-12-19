#!/usr/bin/env python
"""One command that says whether the repo is green, and how long it takes.

SPEC §11 names the gates; this runs them in the order a reviewer reads them: lint,
types, tests, the branch-coverage tiers. `--acceptance` adds SPEC §14 on top, and `--frontend`
adds the web gate. The full coverage gate takes minutes, so the default is a slice — the point
of `--slice` is that iterating against a 2300-test suite is not a feedback loop, it is a
parking lot.

Coverage is measured as coverage.py's `percent_branches_covered`, never the blended
`percent_covered` (SPEC §11 "Measured how"). A tier with no branches reports n/a rather
than 100, because a module with no code has no arcs to cover.

    uv run python scripts/gate.py --slice ai            # the AI corridor only
    uv run python scripts/gate.py --full --frontend     # everything CI should run
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
SCRATCH: Final[Path] = ROOT / ".scratch"

#: SPEC §11's risk-weighted floors, verbatim.
TIERS: Final[tuple[tuple[str, tuple[str, ...], float], ...]] = (
    (
        "domain/*, normalization/*",
        ("src/genealogy_pro/domain/", "src/genealogy_pro/normalization/"),
        95.0,
    ),
    (
        "evidence/policy.py, evidence/scoring.py",
        ("src/genealogy_pro/evidence/policy.py", "src/genealogy_pro/evidence/scoring.py"),
        95.0,
    ),
    ("gedcom/ (parse, serialize, repair)", ("src/genealogy_pro/gedcom/",), 95.0),
    #: Not in SPEC §11's table because §11 predates these modules. Redaction is a privacy
    #: guarantee: an uncovered branch in it is a path no test has ever walked, which is exactly
    #: the kind of thing a leak travels through. The floor is the top tier's, not a new one.
    ("privacy/, reports/", ("src/genealogy_pro/privacy/", "src/genealogy_pro/reports/"), 95.0),
    #: SPEC §11 does not list these (it predates M3-M5), but they are guarantee-bearing:
    #: identity (zero auto-merge), retrieval and planner (refuse-to-answer). The floor is the
    #: top tier's, not a new one, so an uncovered branch in them is a path no test has walked.
    ("identity/", ("src/genealogy_pro/identity/",), 95.0),
    ("fan/", ("src/genealogy_pro/fan/",), 95.0),
    ("migration/", ("src/genealogy_pro/migration/",), 95.0),
    ("mcp/", ("src/genealogy_pro/mcp/",), 75.0),
    ("retrieval/, planner/", ("src/genealogy_pro/retrieval/", "src/genealogy_pro/planner/"), 95.0),
    (
        "storage/, capture/, packs/",
        ("src/genealogy_pro/storage/", "src/genealogy_pro/capture/", "src/genealogy_pro/packs/"),
        85.0,
    ),
    ("app/routes", ("src/genealogy_pro/app/routes/",), 75.0),
    ("providers/, ai/", ("src/genealogy_pro/providers/", "src/genealogy_pro/ai/"), 60.0),
)

#: Slices are named after the risk they cover, not after directories, so the flag reads
#: as a question ("is the AI corridor green?") rather than a path. Every entry below is a
#: file that exists; a slice that silently matches nothing is a gate that reports GREEN
#: while testing zero code.
SLICES: Final[dict[str, list[str]]] = {
    "ai": [
        "tests/unit/ai",
        "tests/integration/test_ai_transcribe_cli.py",
        "tests/integration/test_ai_draft_cli.py",
        "tests/integration/test_ai_recorded_fixtures.py",
        "tests/integration/test_ai_status_api.py",
        "tests/integration/test_ai_off_surfaces.py",
        "tests/integration/test_transcript_repository.py",
    ],
    "core": ["tests/unit/domain", "tests/unit/normalization", "tests/unit/evidence"],
    "gedcom": ["tests/unit/gedcom"],
    "storage": [
        "tests/unit/storage",
        "tests/integration/test_backup_restore.py",
        "tests/integration/test_storage_engine.py",
        "tests/integration/test_import.py",
    ],
    "cli": [
        "tests/unit/test_cli.py",
        "tests/integration/test_chain_cli.py",
        "tests/integration/test_conflicts_cli.py",
        "tests/integration/test_coverage_cli.py",
        "tests/integration/test_review_cli.py",
        "tests/integration/test_tree_cli.py",
    ],
    "api": [
        "tests/integration/test_chain_api.py",
        "tests/integration/test_review_api.py",
        "tests/integration/test_tree_api.py",
        "tests/integration/test_conflicts_api.py",
        "tests/integration/test_coverage_api.py",
        "tests/integration/test_api_concurrency.py",
    ],
    "packs": ["tests/unit/packs", "tests/integration/test_pack_wiring.py"],
    "privacy": [
        "tests/unit/privacy",
        "tests/integration/test_privacy_cli.py",
    ],
    "reports": [
        "tests/unit/reports",
        "tests/integration/test_report_cli.py",
        "tests/integration/test_report_api.py",
    ],
    # M4's risk is a wrong answer that reads like an honest one: scoring that drops a real match,
    # a budget that hides what it cut, a plan that stops matching the question it came from.
    "retrieval": [
        "tests/unit/retrieval",
        "tests/unit/planner",
        "tests/integration/test_retrieval_engine.py",
        "tests/integration/test_graphrag_api.py",
    ],
    "layering": ["tests/unit/test_layering.py"],
    "browser": ["tests/e2e"],
}


#: Full-suite baseline measured on the Windows dev box on 2026-12-19: 4004 s (2985 passed,
#: 2 skipped, branch coverage over slow SQLite fsync storage). 7200 s leaves headroom without
#: masking a genuinely hung stage.
STAGE_TIMEOUT_SECONDS: Final[int] = 7200


def run(args: list[str], *, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """Run a gate command, resolving Windows' `.CMD` shims.

    `subprocess.run` with a list does not apply PATHEXT, so a bare `npm` on Windows is a
    FileNotFoundError rather than a missing gate. `shutil.which` is the honest resolution: if npm
    is genuinely absent, it returns None and the command still fails loudly.
    """
    resolved = [str(shutil.which(args[0]) or args[0]), *args[1:]]
    return subprocess.run(
        resolved,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=STAGE_TIMEOUT_SECONDS,
        check=False,
    )


#: Every stage this run executed, in order, with its verdict. The run record is built from this,
#: so a stage that never ran cannot be reported as having passed.
STAGES: Final[list[tuple[str, bool]]] = []

#: The tail of each stage's output, keyed by label, so the record can carry the numbers the
#: log used to be the only place they existed. Acceptance stages keep their full stdout.
STAGE_OUTPUT: Final[dict[str, str]] = {}

RECORDS: Final[Path] = SCRATCH / "gate-records"


def report(label: str, result: subprocess.CompletedProcess[str]) -> bool:
    ok = result.returncode == 0
    STAGES.append((label, ok))
    STAGE_OUTPUT[label] = (result.stdout or "")[-20000:]
    tail = (result.stdout if ok else result.stderr or result.stdout).strip().splitlines()
    print(f"{'OK  ' if ok else 'FAIL'}  {label}")
    for line in tail[-4:]:
        print(f"      {line}")
    return ok


def coverage_tiers(coverage_json: Path) -> tuple[list[str], bool]:
    """Print each SPEC §11 tier against its floor, using the branch metric only."""
    data = json.loads(coverage_json.read_text(encoding="utf-8"))
    files = {path.replace("\\", "/"): item for path, item in data["files"].items()}
    lines: list[str] = []
    all_pass = True
    for name, prefixes, floor in TIERS:
        covered = total = 0
        for path, item in files.items():
            if any(path.startswith(prefix) for prefix in prefixes):
                covered += len(item["executed_branches"])
                total += len(item["executed_branches"]) + len(item["missing_branches"])
        if total == 0:
            lines.append(f"  {name:<44} n/a (no branches)   floor {floor:.0f}%")
            continue
        percent = 100.0 * covered / total
        ok = percent >= floor
        all_pass = all_pass and ok
        lines.append(
            f"  {name:<44} {covered}/{total}  {percent:.2f}%  floor {floor:.0f}%  "
            f"{'OK' if ok else 'FAIL'}"
        )
    total_branches = data["totals"]["covered_branches"]
    all_branches = data["totals"]["num_branches"]
    lines.append(
        f"  overall: {total_branches}/{all_branches} branches "
        f"({data['totals']['percent_branches_covered']:.2f}%), "
        f"{data['totals']['percent_covered']:.2f}% lines"
    )
    return lines, all_pass


def static_checks() -> list[str]:
    """Lint and types. Cheap, and the first thing a reviewer looks at."""
    failures: list[str] = []
    for label, cmd in (
        ("ruff format", ["uv", "run", "ruff", "format", "--check", "src", "tests", "scripts"]),
        ("ruff check", ["uv", "run", "ruff", "check", "src", "tests", "scripts"]),
        ("mypy", ["uv", "run", "mypy", "src", "scripts"]),
        (
            "workspace hygiene",
            ["uv", "run", "python", "scripts/check_workspace.py", "--strict"],
        ),
    ):
        if not report(label, run(cmd)):
            failures.append(label)
    return failures


def backend_checks(slice_name: str | None, full: bool) -> list[str]:
    """Tests, and the SPEC §11 tier floors when coverage was collected."""
    if full:
        # tests/e2e is excluded here on purpose: it needs a Chromium binary, which the CI
        # backend job does not install. `--browser` is the gate that owns it, after
        # `playwright install`. A full suite that silently runs a browser test on a machine
        # with no browser is a RED gate that looks like a code failure.
        result = run(
            [
                "uv",
                "run",
                "pytest",
                "--ignore=tests/e2e",
                "--cov=src/genealogy_pro",
                "--cov-branch",
                f"--cov-report=json:{SCRATCH / 'coverage.json'}",
            ]
        )
        failures = (
            [] if report("backend suite (full, branch coverage)", result) else ["backend suite"]
        )
        tiers_path = SCRATCH / "coverage.json"
        if tiers_path.exists():
            lines, tiers_ok = coverage_tiers(tiers_path)
            print("\nSPEC §11 branch tiers:")
            for line in lines:
                print(line)
            if not tiers_ok:
                failures.append("coverage tiers")
        return failures

    # No `-q` here: `addopts` in pyproject.toml already carries it, and a second one puts pytest at
    # quiet level 2, which never prints the "N passed" line — the one number the run record wants.
    result = run(["uv", "run", "pytest", *SLICES[slice_name or "core"]])
    return [] if report(f"backend suite ({slice_name})", result) else ["backend suite"]


def frontend_checks() -> list[str]:
    """Lint, tests and build of the SPA. A build that fails is a gate failure, not a warning."""
    failures: list[str] = []
    for label, cmd in (
        ("frontend lint", ["npm", "run", "lint"]),
        ("frontend tests", ["npm", "run", "test", "--", "--run"]),
        ("frontend build", ["npm", "run", "build"]),
    ):
        if not report(label, run(cmd, cwd=ROOT / "web")):
            failures.append(label)
    return failures


def write_record(started: float, failures: list[str]) -> Path:
    """Write the machine-readable account of this run, under the scratch root the plan names.

    `tasks/plan-gate-trust-2026-11-19.md` task 1.1: the ledger cites gate runs in prose, and a
    citation to a run nobody can re-read is worth nothing. This file is what a citation points at:
    the revision that was tested, the command that asked for it, every stage with its verdict, and
    the counts the pre-record logs never printed. It is written whatever the verdict was, because a
    RED run is evidence too.
    """
    RECORDS.mkdir(parents=True, exist_ok=True)
    where = RECORDS / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    stages = [{"name": name, "ok": ok} for name, ok in STAGES]
    counts = _counts_from(STAGES)
    record = {
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": round(time.time() - started, 1),
        "argv": sys.argv[1:],
        "revision": _git("rev-parse", "HEAD"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        # The gate's own verdict, not a re-derivation from the stage list: `coverage tiers` lands in
        # `failures` without ever passing through `report()`, so stages alone could call a RED run
        # GREEN. A record that disagrees with the log line it accompanies is worse than no record.
        "verdict": "GREEN" if not failures else "RED",
        "failures": failures,
        "stages": stages,
        "counts": _coverage_counts(counts, started),
    }
    where.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"record: {where.relative_to(ROOT).as_posix()}")
    return where


def _coverage_counts(counts: dict[str, object], started: float) -> dict[str, object]:
    """Fold the tier numbers into the record, from this run's coverage file only.

    The pre-record gate logs never printed test counts or tier figures, which is why ten ledger
    lines are warnings today. `coverage.json` has always had them; the record is where they stop
    being prose-only. The mtime test is what keeps a `--slice` run — which collects no coverage
    at all — from adopting the tier numbers of some earlier full run and passing them off as its
    own.
    """
    path = SCRATCH / "coverage.json"
    if path.is_file() and path.stat().st_mtime >= started:
        totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
        counts["branches"] = {
            "covered": totals["covered_branches"],
            "total": totals["num_branches"],
            "percent": round(totals["percent_branches_covered"], 2),
        }
        counts["lines_percent"] = round(totals["percent_covered"], 2)
    return counts


def _git(*args: str) -> str:
    probe = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return probe.stdout.strip() if probe.returncode == 0 else ""


def _counts_from(stages: list[tuple[str, bool]]) -> dict[str, object]:
    """Counts a reviewer should not have to re-derive by hand: items verified, tests, tiers.

    The pre-record gate logs never printed any of this, which is why the ledger has ten lines the
    checker can only warn about. From here on the numbers are in the record, so the warning clears.
    """
    counts: dict[str, object] = {}
    for label, _ok in stages:
        if "acceptance" not in label:
            continue
        # `SPEC §14 acceptance (scripts/m1_acceptance.py)` — the runner's own name is what a
        # reader wants in the record, so take it from the pattern the labels have.
        found_name = re.search(r"(m\d_acceptance)", label)
        named = found_name.group(1) if found_name else label
        output = STAGE_OUTPUT.get(label, "")
        # No filter on the stage's verdict: a RED run's tally is the number a reader needs most. The
        # runner prints what it verified even when the run as a whole failed, and hiding that would
        # make a RED record less informative than a GREEN one.
        found = re.search(r"(\d+) of (\d+)[^\n]{0,40}?items verified", output)
        if found:
            tally: dict[str, int] = {
                "verified": int(found.group(1)),
                "total": int(found.group(2)),
            }
            summary = next((line for line in output.splitlines() if "items verified" in line), "")
            skipped = re.search(r"(\d+) skipped", summary)
            failed = re.search(r"(\d+) failed", summary)
            if skipped:
                tally["skipped"] = int(skipped.group(1))
            if failed:
                tally["failed"] = int(failed.group(1))
            counts[named] = tally
    for label, _ok in stages:
        if "backend suite" not in label:
            continue
        # A slice's pass count is not the suite's: name the key after the stage, so a citation to a
        # `--slice` record cannot read as evidence about the full suite.
        paren = re.search(r"backend suite \((.*)\)", label)
        scope = paren.group(1).split(",")[0].strip() if paren else "core"
        key = "backend_tests_passed" if scope == "full" else f"tests_passed_{scope}"
        output = STAGE_OUTPUT.get(label, "")
        passed = re.search(r"(\d+) passed", output)
        if passed:
            counts[key] = int(passed.group(1))
        failed = re.search(r"(\d+) failed", output)
        if failed:
            counts[f"{key}_failed"] = int(failed.group(1))
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the repo's quality gates.")
    parser.add_argument(
        "--slice", choices=sorted(SLICES), help="Run only the named test slice (fast inner loop)."
    )
    parser.add_argument(
        "--full", action="store_true", help="Run the whole suite with branch coverage."
    )
    parser.add_argument("--frontend", action="store_true", help="Run the web lint/test/build gate.")
    parser.add_argument(
        "--acceptance",
        action="store_true",
        help="Run SPEC §14 acceptance, one script per milestone.",
    )
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Run the SPEC §11 Playwright path tests (needs Chromium; builds the SPA if needed).",
    )
    parser.add_argument(
        "--skip-static",
        action="store_true",
        help="Skip ruff and mypy (tests only). Useful mid-edit.",
    )
    parser.add_argument(
        "--skip-claims",
        action="store_true",
        help="Skip the ledger-citation stage: only for a run that is itself the proof of a"
        " doc fix that has not landed yet.",
    )
    args = parser.parse_args()

    if not args.slice and not args.full:
        parser.error("choose --slice NAME or --full")

    if not shutil.which("uv"):
        print("uv is not on PATH; the gates are written around it.", file=sys.stderr)
        return 2

    SCRATCH.mkdir(exist_ok=True)
    started = time.time()
    failures: list[str] = []
    if not args.skip_static:
        failures += static_checks()
    failures += backend_checks(args.slice, args.full)
    if args.frontend:
        failures += frontend_checks()
    if args.browser:
        # The e2e paths serve the SPA from web/dist, so the bundle has to exist before the
        # browser opens it. Cheap when it is already there, mandatory when it is not.
        if not report(
            "frontend build (needed by the e2e paths)",
            run(["npm", "run", "build"], cwd=ROOT / "web"),
        ):
            failures.append("frontend build for browser paths")
        elif not report("browser paths (Playwright)", run(["uv", "run", "pytest", "tests/e2e"])):
            failures.append("browser paths")
    if args.acceptance:
        for script in (
            "scripts/m1_acceptance.py",
            "scripts/m2_acceptance.py",
            "scripts/m4_acceptance.py",
        ):
            outcome = run(["uv", "run", "python", script])
            label = f"SPEC §14 acceptance ({script})"
            if not report(label, outcome):
                failures.append(f"acceptance {script}")
            STAGE_OUTPUT[label] = outcome.stdout

    # Last, and on by default: the changelog says what it says, and this is the stage that asks
    # for the artifact behind each claim. `--skip-claims` exists for the one honest case — a
    # gate run whose purpose is to be the proof of a document fix that has not landed yet.
    if not args.skip_claims and not report(
        "changelog gate claims (every citation re-read)",
        run(["uv", "run", "python", "scripts/check_gate_claims.py"]),
    ):
        failures.append("changelog gate claims")

    verdict = "GREEN" if not failures else "RED: " + ", ".join(failures)
    write_record(started, failures)
    print(f"\n{time.time() - started:.1f}s — {verdict}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
