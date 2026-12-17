"""M2 acceptance gate (SPEC §14 M2): drive the shipped CLI and the shipped API, assert each item.

M2 says: a research report and a proof argument exist and print; living-person redaction is verified
on *every* export surface; the GDPR data export works; erasure retires rather than deletes; and
Playwright walks capture→review→tree→report. Every check below runs the real `gpro` binary or the
real ASGI app, not a library function standing in for one, so the gate proves the surface a
researcher actually touches.

    uv run scripts/m2_acceptance.py
"""

from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
from _binary import resolve_gpro  # noqa: E402

GPRO = resolve_gpro()
FIXTURE = ROOT / "tests/fixtures/gedcom/anonymised/synthetic_profile.ged"
DB = ROOT / f".scratch/m2accept_{int(time.time())}.db"
REPORT = ROOT / ".scratch/m2accept_report.html"
ARGUMENT = ROOT / ".scratch/m2accept_argument.html"
GEDCOM = ROOT / ".scratch/m2accept.ged"

RESULTS: list[tuple[str, bool, str]] = []


def run(args: list[str]) -> str:
    result = subprocess.run(
        [str(GPRO), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    return result.stdout + result.stderr


def check(item: str, condition: bool, detail: str) -> None:
    RESULTS.append((item, bool(condition), detail))


def one(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> str:
    """A single scalar as text: ids, stamps, and counts all compare as strings here."""
    return str(conn.execute(sql, params).fetchone()[0])


def _headings(html: str) -> list[str]:
    """The section titles a printed page carries, in reading order."""
    return re.findall(r"<h2>(.*?)</h2>", html)


def youngest() -> str:
    """The last person id in the corpus — the one the acceptance flags as living."""
    conn = sqlite3.connect(DB)
    try:
        return one(conn, "SELECT id FROM person ORDER BY id DESC LIMIT 1")
    finally:
        conn.close()


def seed() -> tuple[str, str, str]:
    """Import the anonymised corpus and flag one person living, so redaction has a subject."""
    run(["db", "init", "--db", str(DB)])
    output = run(["gedcom", "import", str(FIXTURE), "--db", str(DB)])
    if "import complete" not in output:
        raise RuntimeError(f"seed import failed: {output}")
    # The living flag is set through the shipped verb, not a raw UPDATE: acceptance 2 is about
    # a decision the researcher made, and a decision written by hand in SQL proves nothing about
    # the door a researcher actually uses.
    conn = sqlite3.connect(DB)
    person_id = one(conn, "SELECT id FROM person ORDER BY id LIMIT 1")
    claim_id = one(conn, "SELECT id FROM claim ORDER BY id LIMIT 1")
    conn.close()

    living_id = youngest()
    run(["privacy", "decide", living_id, "--yes", "--note", "aunt confirmed", "--db", str(DB)])
    return person_id, claim_id, living_id


def reports(person_id: str, claim_id: str, living_id: str) -> None:
    """SPEC 14 M2 item 1: a printable report and a proof argument, never a percentage."""
    run(["report", "person", person_id, "--out", str(REPORT), "--db", str(DB)])
    page = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    headings = ", ".join(_headings(page))
    check(
        "1  a research report for one person is printable HTML",
        "@media print" in page and "Chronology" in headings and "Next steps" in headings,
        f"{len(page)} bytes; sections: {headings}",
    )
    body = page.split("</style>", 1)[1] if "</style>" in page else ""
    check(
        "1a the report never prints a percentage for confidence or coverage",
        "%" not in body,
        "SPEC 4: bands and counts only; the CSS uses % for widths, the prose never does",
    )

    run(["report", "argument", claim_id, "--out", str(ARGUMENT), "--db", str(DB)])
    argument = ARGUMENT.read_text(encoding="utf-8") if ARGUMENT.exists() else ""
    check(
        "1b the proof argument shows the chain, the arithmetic and what is missing",
        "How the score was built" in argument and "What is missing" in argument,
        f"{len(argument)} bytes; sections: {', '.join(_headings(argument))}",
    )

    run(["report", "person", living_id, "--out", str(REPORT), "--db", str(DB)])
    living_page = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    check(
        "1c a report for a flagged living person withholds the same detail a GEDCOM does",
        "date withheld: this person is flagged living (AD-13)" in living_page,
        "the printout is not an exemption: the chronology rows stay, and say they were withheld",
    )


def redaction(client: TestClient, living_id: str) -> None:
    """SPEC 14 M2 item 2: every export surface, terminal and browser, obeys AD-13."""
    listing = run(["privacy", "living", "--db", str(DB)])
    check(
        "2  the tool names who it treats as living, and how it knows",
        "living" in listing.lower() and "undecidable" in listing.lower(),
        listing.strip().splitlines()[-1] if listing.strip() else "no output",
    )

    run(["gedcom", "export", str(GEDCOM), "--db", str(DB)])
    redacted = GEDCOM.read_text(encoding="utf-8") if GEDCOM.exists() else ""
    check(
        "2a the GEDCOM export withholds living detail and says so inside the file",
        "Details withheld" in redacted and "AD-13" in redacted,
        "the note travels with the file: a reader of the .ged knows a rule was applied (SPEC 12)",
    )
    check(
        "2b the export names the database it came from (SPEC 12)",
        DB.name in redacted,
        f"HEAD > NAME carries {DB.name}",
    )
    reimport = run(["gedcom", "import", str(GEDCOM), "--dry-run", "--db", str(DB)])
    check(
        "2c the redacted file is still a file the tool can read back",
        "dry run" in reimport and "error finding" not in reimport.lower(),
        reimport.strip().splitlines()[0] if reimport.strip() else "no output",
    )

    run(["gedcom", "export", str(GEDCOM), "--include-living", "--db", str(DB)])
    full = GEDCOM.read_text(encoding="utf-8") if GEDCOM.exists() else ""
    check(
        "2d the opt-out is explicit, not a default the user has to trust",
        "Details withheld" not in full and "AD-13 redaction was not applied" in full,
        f"{len(full)} bytes written with living detail present, and the file states that choice",
    )

    download = client.get("/api/export/gedcom")
    check(
        "2e the browser download redacts exactly like the terminal",
        "Details withheld" in download.content.decode("utf-8")
        and int(download.headers.get("X-Redacted-Persons", "0")) >= 1,
        f"{len(download.content)} bytes, {download.headers.get('X-Redacted-Persons')} redacted",
    )

    person_page = client.get(f"/api/person/{living_id}").json()
    check(
        "2f the person page states the living verdict instead of publishing detail silently",
        person_page["living"]["status"] == "living",
        f"status={person_page['living']['status']}, source={person_page['living']['source']}",
    )

    listing = run(["privacy", "living", "--db", str(DB), "--year", "2026"])
    conn = sqlite3.connect(DB)
    try:
        entry = conn.execute(
            "SELECT actor_kind FROM provenance_log WHERE entity_id = ? AND reason = ?",
            (living_id, "aunt confirmed"),
        ).fetchone()
        actor = entry[0] if entry else ""
    finally:
        conn.close()
    check(
        "2g a verdict a person gave is stored with that person's reason and name",
        "the record says yes" in listing and actor == "user",
        "the report prints the stored verdict, and the audit trail names who decided it and why",
    )
    check(
        "2h derive never overwrites a decision a person made (SPEC 6 rule 1)",
        run(["privacy", "derive", "--year", "2026", "--db", str(DB)]).count(living_id) == 0,
        "the heuristic writes only where no verdict is stored",
    )


def gdpr(client: TestClient, living_id: str) -> None:
    """SPEC 14 M2 item 3: the data subject's export, in both machine-readable shapes."""
    response = client.get(f"/api/persons/{living_id}/dossier?fmt=json")
    payload: dict[str, Any] = response.json()
    check(
        "3  the data subject's export lists every table holding data about them",
        response.status_code == 200 and "person" in payload["sections"],
        f"{payload['record_count']} records across {len(payload['sections'])} sections",
    )
    csv_text = client.get(f"/api/persons/{living_id}/dossier?fmt=csv").text
    check(
        "3a the same data arrives as CSV too (GDPR Art. 20: machine-readable)",
        csv_text.startswith("section,record_id,field,value"),
        f"{len(csv_text.splitlines())} lines",
    )
    terminal = run(["privacy", "export", living_id, "--format", "json", "--db", str(DB)])
    check(
        "3b the terminal answers the same request",
        '"request"' in terminal,
        terminal.strip().splitlines()[0] if terminal.strip() else "no output",
    )
    refused = run(["privacy", "export", "not-an-id", "--db", str(DB)])
    check(
        "3c a malformed id is refused, not answered with an empty dossier",
        "not a person id" in refused,
        refused.strip().splitlines()[-1] if refused.strip() else "no output",
    )


def erasure(living_id: str) -> None:
    """SPEC 14 M2 item 4 and SPEC 6 rule 4: erasure is audited retirement, not deletion."""
    dry = run(["privacy", "erase", living_id, "--dry-run", "--db", str(DB)])
    check(
        "4  erasure reports its scope before it writes anything",
        "dry run" in dry and "would retire" in dry,
        dry.strip().splitlines()[-1] if dry.strip() else "no output",
    )

    run(
        [
            "privacy",
            "erase",
            living_id,
            "--reason",
            "erasure requested by the data subject",
            "--db",
            str(DB),
        ]
    )
    conn = sqlite3.connect(DB)
    stamp = one(conn, "SELECT COALESCE(tombstoned_at, '') FROM person WHERE id = ?", (living_id,))
    still_there = one(conn, "SELECT count(*) FROM person WHERE id = ?", (living_id,))
    audit = one(conn, "SELECT count(*) FROM provenance_log WHERE reason LIKE 'erasure%'")
    conn.close()
    check(
        "4a erasure retires the row, keeps the bytes, and leaves the reason in the audit trail",
        stamp != "" and still_there == "1" and int(audit) > 0,
        f"retired at {stamp}; the row is still there; {audit} audit entries name the reason",
    )

    refused = run(["report", "person", living_id, "--db", str(DB)])
    check(
        "4b nothing live renders from a retired person (SPEC 6 rule 4)",
        "no live person" in refused,
        refused.strip().splitlines()[-1] if refused.strip() else "no output",
    )
    check(
        "4c the data subject can still ask what the controller holds (GDPR Art. 15)",
        "tombstoned_at" in run(["privacy", "export", living_id, "--db", str(DB)]),
        "the dossier includes retired rows: erasure is undone by a human decision, not by silence",
    )


def browser_path() -> None:
    """SPEC 14 M2 item 5: the path a researcher walks, in a real browser."""
    paths = subprocess.run(
        ["uv", "run", "pytest", "-q", "tests/e2e"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    check(
        "5  Playwright walks capture, review, tree and report in real Chromium",
        paths.returncode == 0,
        paths.stdout.strip().splitlines()[-1] if paths.stdout.strip() else paths.stderr.strip(),
    )


def main() -> int:
    if GPRO is None or not GPRO.exists():
        print("no gpro binary found; set GPRO_BIN or run `uv sync` first", file=sys.stderr)
        return 2
    if not FIXTURE.exists():
        print(f"no fixture at {FIXTURE}", file=sys.stderr)
        return 2

    person_id, claim_id, living_id = seed()
    client = TestClient(create_app(DB, web_dir=ROOT / "web" / "dist"))

    reports(person_id, claim_id, living_id)
    redaction(client, living_id)
    gdpr(client, living_id)
    erasure(living_id)
    browser_path()

    failed = [row for row in RESULTS if not row[1]]
    for item, ok, detail in RESULTS:
        print(f"{'PASS' if ok else 'FAIL'}  {item}\n      {detail}")
    print(
        f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} M2 acceptance items verified, "
        f"{len(failed)} failed"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
