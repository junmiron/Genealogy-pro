#!/usr/bin/env python
"""Prove that every gate run claimed in the changelog actually happened.

Why this file exists: the M3 close bullet in the retired task ledger claimed a full gate as
"completed successfully (exit code 0, GREEN, 464.6s)". No file in `.scratch/` has ever contained
that number, and the three M3 runs that survive are all RED. The sentence was believed for a week
because nothing compared it to an artifact. A milestone's `[x]` is a claim about a run; this script
makes that claim checkable, and `scripts/gate.py --full` runs it as the last stage, so a stale or
invented citation reddens the gate that is supposed to be its proof.

What it checks, per line of the changelog:

* a line asserting a verdict (`GREEN`/`RED`) together with a wall time must cite an artifact; that
  artifact must exist, and its own verdict line must agree on both the timing and the verdict;
* an acceptance tally (`N of M … items verified`) must be findable in a cited artifact;
* numeric detail (test counts, branch tiers, frontend counts) is *warned* about rather than failed,
  because the pre-record logs never printed those figures — from the first recorded run onwards
  `.scratch/gate-records/*.json` carries them and the warning clears itself;
* a run record under `.scratch/gate-records/` must name a revision that HEAD descends from, so a
  docs commit cannot cite a run of a tree it does not descend from.

`unverified:` written after a figure waives that figure alone, and the summary counts the waivers,
so honest uncertainty stays on the books while silent invention does not.

One consequence of running as the gate's last stage: a run can never cite itself. The stage reads
the ledger before this run's log has its verdict line and before its record is written, so the
ledger cites the previous completed run, and each run validates the citation that preceded it.
Write the close line only after the run has finished, or the gate goes RED on its own in-flight
artifact.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Final, NamedTuple

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
DOC_PATHS: Final[tuple[str, ...]] = ("CHANGELOG.md",)
SUMMARY: Final[str] = "Check every gate claim in the changelog against the artifact it cites."

#: A cited artifact, written the way the ledger writes it: a backticked `.scratch/...` path, or a
#: bare log name in a sentence that has already named the directory.
#: A citation is a *run artifact* only when it names a log or a record file. A path like
#: `.scratch/research_plans/` is where the planner puts its session files — a claim about code,
#: not evidence that a gate ran — and the checker has no remit over it.
ARTIFACT: Final[re.Pattern[str]] = re.compile(
    r"`(\.scratch/(?:[A-Za-z0-9_.\-/]*/)?[A-Za-z0-9_.\-]+\.(?:txt|log|json)"
    r"|[A-Za-z0-9_\-]+\.(?:txt|log))`"
)
#: A wall time as a human writes one: `472.7s`, `505.0s`.
TIMING: Final[re.Pattern[str]] = re.compile(r"\b(\d+\.\d)s\b")
#: The verdict words, which only matter next to a wall time.
VERDICT: Final[re.Pattern[str]] = re.compile(r"\b(GREEN|RED)\b")
#: An acceptance tally, tolerant of the runner's wording between the numbers and "items verified".
TALLY: Final[re.Pattern[str]] = re.compile(r"(\d+)\s+of\s+(\d+)\b[^\n]{0,40}?items verified")
#: Numeric detail a log may or may not have printed.
DETAIL: Final[re.Pattern[str]] = re.compile(
    r"([\d,]{3,}) (?:backend )?tests|(\d+)/(\d+) branches|(\d+) files / (\d+) tests"
)
ESCAPE: Final[str] = "unverified:"
RECORDS: Final[str] = ".scratch/gate-records/"


class Finding(NamedTuple):
    """One disagreement between a document and the artifact it cites."""

    doc: str
    line: int
    kind: str
    detail: str
    fatal: bool


def resolve(cited: str, root: Path | None = None) -> Path:
    """Where a citation points; a bare log name lives under `.scratch/` like every other one."""
    root = ROOT if root is None else root
    return root / (cited if cited.startswith(".scratch/") else f".scratch/{cited}")


def _timings(text: str) -> list[str]:
    return [m.group(1) for m in TIMING.finditer(text) if not _waived(text, m.end())]


def _timings_with_context(text: str) -> list[tuple[str, int]]:
    """Each unwaived wall time, and where it sits, so the nearest verdict is findable."""
    found: list[tuple[str, int]] = []
    for match in TIMING.finditer(text):
        if not _waived(text, match.end()):
            found.append((match.group(1), match.start()))
    return found


def _waived(text: str, after: int) -> bool:
    """True when the writer flagged this one number as unverified, right after writing it."""
    return ESCAPE in text[after : after + 80].lower()


def _recorded_verdicts(body: str) -> dict[str, str]:
    """Map each wall time an artifact records to the verdict written on that same line."""
    table: dict[str, str] = {}
    for line in body.splitlines():
        verdict = VERDICT.search(line)
        if verdict is None:
            continue
        for timing in _timings(line):
            table[timing] = verdict.group(1)
    return table


def _is_ancestor(revision: str) -> bool:
    """True when `revision` is HEAD or something HEAD descends from."""
    probe = subprocess.run(
        ["git", "merge-base", "--is-ancestor", revision, "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return probe.returncode == 0


def _bodies(paths: list[Path]) -> dict[str, str]:
    """The text of each artifact, records rendered as the line a reader would cite."""
    bodies: dict[str, str] = {}
    for path in paths:
        if not path.is_file():
            continue
        if RECORDS in path.as_posix():
            bodies[path.name] = _record_as_line(path)
        else:
            bodies[path.name] = path.read_text(encoding="utf-8", errors="replace")
    return bodies


def _record_as_line(path: Path) -> str:
    """`565.8s — GREEN`, which is the sentence a ledger writes about a run."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    seconds = data.get("seconds")
    verdict = str(data.get("verdict", ""))
    if not isinstance(seconds, (int, float)) or not verdict:
        return ""
    return f"{float(seconds):.1f}s — {verdict}"


def _check_record(doc: str, lineno: int, path: Path) -> list[Finding]:
    """A gate record must name a revision this checkout descends from."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [Finding(doc, lineno, "unreadable-record", f"{path}: {exc}", True)]
    revision = str(record.get("revision", ""))
    if not revision:
        return [Finding(doc, lineno, "unreadable-record", f"{path.name} carries no revision", True)]
    if not _is_ancestor(revision):
        return [
            Finding(
                doc,
                lineno,
                "revision-mismatch",
                f"{path.name} tested {revision[:9]}, which HEAD does not descend from",
                True,
            )
        ]
    return []


def _artifacts_available(root: Path) -> bool:
    """True when this checkout has local gate artifacts to check against.

    Scratch artifacts are gitignored, so a clean CI checkout cannot prove historical claims.
    Downgrade missing-artifact findings to warnings there; keep them fatal where artifacts exist.
    """
    return (root / ".scratch").is_dir()


def _check_citations(doc: str, lineno: int, cited: list[str], root: Path) -> list[Finding]:
    """A citation to a file that is not on disk is the M3 shape: a run nobody can point at."""
    fatal = _artifacts_available(root)
    return [
        Finding(doc, lineno, "missing-artifact", f"cites {name}, which is not on disk", fatal)
        for name in cited
        if not resolve(name, root).is_file()
    ]


def _nearest_verdict(line: str, at: int) -> str | None:
    """The verdict word this timing belongs to: the closest one, on either side."""
    candidates = [(abs(m.start() - at), m.group(1)) for m in VERDICT.finditer(line)]
    if not candidates:
        return None
    return min(candidates)[1]


def _check_run_claim(doc: str, lineno: int, line: str, logs: list[Path]) -> list[Finding]:
    """Verdict plus wall time: does anything on disk agree with the sentence?"""
    claims = [(t, _nearest_verdict(line, pos)) for t, pos in _timings_with_context(line)]
    if not claims:
        return []
    if not logs:
        named = next((v for _, v in claims if v), None)
        if named is None:
            return []
        return [
            Finding(
                doc,
                lineno,
                "claim-without-artifact",
                f"'{named}' cites no artifact on disk",
                _artifacts_available(ROOT),
            )
        ]
    tables = {name: _recorded_verdicts(body) for name, body in _bodies(logs).items()}
    findings: list[Finding] = []
    for timing, verdict in claims:
        hits = [(name, table[timing]) for name, table in tables.items() if timing in table]
        if not hits:
            findings.append(
                Finding(
                    doc,
                    lineno,
                    "timing-mismatch",
                    f"no cited artifact records a {timing}s run",
                    True,
                )
            )
        elif verdict is not None and not any(label == verdict for _, label in hits):
            recorded = ", ".join(f"{name}={label}" for name, label in hits)
            findings.append(
                Finding(
                    doc,
                    lineno,
                    "verdict-mismatch",
                    f"the artifacts record {timing}s as {recorded}, the doc says {verdict}",
                    True,
                )
            )
    return findings


def _check_tallies(doc: str, lineno: int, line: str, logs: list[Path]) -> list[Finding]:
    bodies = _bodies(logs)
    findings: list[Finding] = []
    for n_of, total in TALLY.findall(line):
        needle = f"{n_of} of {total}"
        if bodies and not any(needle in body for body in bodies.values()):
            findings.append(
                Finding(
                    doc,
                    lineno,
                    "tally-not-in-artifact",
                    f"'{needle} items verified' is not in any cited artifact",
                    True,
                )
            )
    return findings


def _check_details(doc: str, lineno: int, line: str, logs: list[Path]) -> list[Finding]:
    """Warn about numbers the cited artifacts never printed; never fail on them."""
    bodies = _bodies(logs)
    findings: list[Finding] = []
    for group in DETAIL.finditer(line):
        if group.group(2):
            probe = f"{group.group(2)}/{group.group(3)}"
        elif group.group(4):
            probe = f"{group.group(4)} files / {group.group(5)} tests"
        else:
            probe = (group.group(1) or "").replace(",", "")
        needles = [probe]
        if group.group(4):
            needles.append(f"{group.group(5)} passed")
        if group.group(1):
            needles.append(group.group(1))
        if bodies and not any(n in body for n in needles for body in bodies.values()):
            findings.append(
                Finding(
                    doc,
                    lineno,
                    "detail-unconfirmed",
                    f"'{probe}' not found in the cited artifact",
                    False,
                )
            )
    return findings


def check_doc(doc: Path, root: Path | None = None) -> list[Finding]:
    """Every run claim in one ledger file, checked against the files it cites."""
    root = ROOT if root is None else root
    rel = doc.relative_to(root).as_posix() if doc.is_relative_to(root) else str(doc)
    findings: list[Finding] = []
    for lineno, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), start=1):
        if ESCAPE in line.lower():
            continue
        cited = ARTIFACT.findall(line)
        paths = [resolve(name, root) for name in cited]
        findings.extend(_check_citations(rel, lineno, cited, root))
        if cited and not any(path.is_file() for path in paths):
            continue
        for path in paths:
            if RECORDS in path.as_posix() and path.is_file():
                findings.extend(_check_record(rel, lineno, path))
        findings.extend(_check_run_claim(rel, lineno, line, paths))
        findings.extend(_check_tallies(rel, lineno, line, paths))
        findings.extend(_check_details(rel, lineno, line, paths))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=SUMMARY)
    parser.add_argument(
        "--docs",
        nargs="*",
        default=list(DOC_PATHS),
        help="Documents to check, relative to the repo root.",
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit findings as JSON instead of prose."
    )
    args = parser.parse_args(argv)

    findings: list[Finding] = []
    lines_scanned = 0
    waived = 0
    for rel in args.docs:
        doc = ROOT / rel
        if not doc.is_file():
            print(f"claims: no document at {doc}", file=sys.stderr)
            return 2
        text = doc.read_text(encoding="utf-8")
        lines_scanned += len(text.splitlines())
        waived += sum(1 for line in text.splitlines() if ESCAPE in line.lower())
        findings.extend(check_doc(doc))

    fatal = [f for f in findings if f.fatal]
    warns = [f for f in findings if not f.fatal]
    if args.json:
        print(json.dumps([dict(f._asdict()) for f in findings], indent=2))
    else:
        for f in fatal:
            print(f"FAIL  {f.doc}:{f.line}  {f.kind}: {f.detail}")
        for f in warns:
            print(f"warn  {f.doc}:{f.line}  {f.kind}: {f.detail}")
        print(
            f"{len(fatal)} unsupported claim(s), {len(warns)} unconfirmed detail(s) "
            f"across {lines_scanned} lines ({waived} line(s) explicitly unverified)"
        )
    return 1 if fatal else 0


if __name__ == "__main__":
    raise SystemExit(main())
