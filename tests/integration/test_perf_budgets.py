"""SPEC §13's three rows that had no test: scoring, search, and a 30,000-record import.

Tree reads and graph walks already carry their own budget tests. These three rows were measured by
hand and never pinned, so a regression in any of them would pass the suite unnoticed -- which is the
opposite of what §13 means by "enforced". Each test builds the corpus the target names, runs the
shipped code over it, and asserts the target as a number.

Every row is timed in a clean subprocess, for the same reason the graph walk is: under coverage
tracing, every Python line is recorded, and a clock in the instrumented process measures the tracer
rather than the work. Raw SQL in the probes is benchmark scaffolding, not a product path.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

#: Three documents per claim, from distinct record types and providers, so the independence and
#: corroboration components do their work on every call instead of hitting a one-record fast path.
SCORING_PROBE: str = """
import json
import time
from genealogy_pro.domain.enums import SourceTier
from genealogy_pro.evidence.scoring import SupportingRecord, score_claim

RECORD_TYPES = ("parish_baptism", "civil_birth", "parish_marriage")
TIERS = (SourceTier.PRIMARY, SourceTier.SECONDARY, SourceTier.USER_GENERATED_TREE)

claims = [
    tuple(
        SupportingRecord(
            evidence_id=f"EV-{index:06d}-{slot}",
            tier=TIERS[(index + slot) % len(TIERS)],
            provider_id=f"PRV-{(index * 7 + slot) % 500:04d}",
            record_type=RECORD_TYPES[slot],
            asserted_quality=(None, 1, 2, 3)[(index + slot) % 4],
            years_since_event=(index + slot) % 120,
        )
        for slot in range(3)
    )
    for index in range(100_000)
]

samples = []
for records in claims:
    started = time.perf_counter()
    score_claim(records)
    samples.append((time.perf_counter() - started) * 1000)

samples.sort()
print(time.strftime("%Y-%m-%d %H:%M:%S"))
print(
    json.dumps(
        {
            "claims": len(samples),
            "mean": sum(samples) / len(samples),
            "p95": samples[int(0.95 * (len(samples) - 1))],
            "max": samples[-1],
        }
    )
)
"""


def test_scoring_a_hundred_thousand_claims_stays_inside_spec_13_s_ten_ms(tmp_path: Path) -> None:
    """SPEC §13: scoring one claim costs under 10 ms, measured across 100,000 of them.

    Three documents per claim, from different providers and tiers, so the independence and
    corroboration components are doing their work rather than short-circuiting. The assertion is on
    the mean and the p95 rather than the single worst sample: a garbage-collection pause is not
    scoring cost, and a clean run of this corpus scores a claim in hundredths of a millisecond.
    """
    probe = tmp_path / "scoring_probe.py"
    probe.write_text(SCORING_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [sys.executable, str(probe)], capture_output=True, text=True, check=True
    )
    stamp, measurement = outcome.stdout.strip().splitlines()
    stats = json.loads(measurement)

    assert stats["claims"] == 100_000
    assert stats["mean"] < 10.0, f"mean claim scoring took {stats['mean']:.2f} ms"
    assert stats["p95"] < 10.0, f"p95 claim scoring took {stats['p95']:.2f} ms"
    print(f"[perf:13-scoring {stamp}] {measurement}")


#: Seeded with raw SQL, searched through the shipped `fts` functions, timed inside the probe.
FTS_PROBE: str = """
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime

from genealogy_pro.storage import fts
from genealogy_pro.storage.migrator import init_database

NOW = datetime(2026, 11, 2, 0, 0, tzinfo=UTC).isoformat()
SURNAMES = ("Seoane", "Outeiro", "Miron", "Perez", "Fdguez", "Meiz", "Castrilo", "Seijo")
GIVEN = ("Aurora", "Uxia", "Amelia", "Adela", "Indalecia", "Eduardo", "Jose", "Manuel")

init_database(sys.argv[1])
db = sqlite3.connect(sys.argv[1])
db.row_factory = sqlite3.Row

with db:
    db.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        ("PRV-0001", "MyHeritage", "trees", NOW),
    )
    db.executemany(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, source_type,"
        " created_at) VALUES (?, 'PRV-0001', ?, ?, ?, 1, 'register', ?)",
        [(f"SRC-{i:05d}", f"Parish register {i}", f"leg. {i}", NOW, NOW) for i in range(2000)],
    )
    db.executemany(
        "INSERT INTO person (id, normalized_name, given_name, surname, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        [
            (
                f"PER-{i:08d}",
                f"{SURNAMES[i % 8]}, {GIVEN[(i // 8) % 8]}",
                GIVEN[(i // 8) % 8],
                SURNAMES[i % 8],
                NOW,
            )
            for i in range(100_000)
        ],
    )
    db.executemany(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at,"
        " segment_ids_json) VALUES (?, ?, 'residence', ?, ?, '[]')",
        [
            (
                f"EV-{i:08d}",
                f"SRC-{i % 2000:05d}",
                f"Baptism of {GIVEN[(i // 8) % 8]} {SURNAMES[i % 8]}",
                NOW,
            )
            for i in range(100_000)
        ],
    )

people = db.execute("SELECT COUNT(*) FROM person").fetchone()[0]
indexed = db.execute("SELECT COUNT(*) FROM person_fts").fetchone()[0]

samples = []
for query in ("Seoane", "Seoane Aurora", "baptism seoane", "godparents"):
    fts.search_people(db, query)
    for _ in range(10):
        started = time.perf_counter()
        fts.search_people(db, query)
        samples.append((time.perf_counter() - started) * 1000)
    started = time.perf_counter()
    fts.search_all(db, query)
    wide = (time.perf_counter() - started) * 1000
    samples.append(wide)

samples.sort()
print(json.dumps({"people": people, "indexed_rows": indexed,
                  "p50": samples[len(samples) // 2],
                  "p95": samples[int(0.95 * (len(samples) - 1))]}))
db.close()
"""


def test_searching_100_000_indexed_rows_answers_inside_the_read_budget(tmp_path: Path) -> None:
    """SPEC §13: a search is a deterministic read, so 100,000 indexed rows answer p95 under 200 ms.

    The §13 read row names a person, a timeline and a tree; the search box is the same kind of read,
    and 100,000 people is the scale SPEC §4 names as the design envelope. The assertion holds the
    index to the budget it was built for rather than to a number invented here.
    """
    probe = tmp_path / "fts_probe.py"
    probe.write_text(FTS_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [sys.executable, str(probe), str(tmp_path / "fts_scale.db")],
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(outcome.stdout)

    assert stats["indexed_rows"] >= 100_000, (
        "the corpus must be the scale the target is written for"
    )
    assert stats["p95"] < 200.0, (
        f"p95 search over {stats['indexed_rows']} rows took {stats['p95']:.2f} ms"
    )


#: §13's deterministic-read row names three surfaces: person, timeline and tree. The tree at the
#: 500-node cap is pinned in test_tree_read.py; this pins the person page, which is the page a click
#: opens -- spine, tree, chronology and conflicts assembled in one read.
PERSON_PAGE_PROBE: str = """
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime

from genealogy_pro.app.person_page import load_person_page
from genealogy_pro.app.tree_view import TreeRead
from genealogy_pro.domain.enums import (
    ClaimStatus,
    ClaimType,
    ConfidenceBand,
    LineageRole,
)
from genealogy_pro.storage.migrator import init_database

NOW = datetime.now(UTC).isoformat()
init_database(sys.argv[1])
db = sqlite3.connect(sys.argv[1])
db.row_factory = sqlite3.Row

#: The same full binary pedigree the tree budget uses: 1023 ancestors, every line proven, so the
#: page has to draw all of them. On top of that each person carries a dated conclusion with its
#: own extract, which is what makes the chronology and the witness sets non-trivial.
with db:
    people = [f"PER-{i:06d}" for i in range(1025)]
    db.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        ("PRV-0001", "Parish archive", "records", NOW),
    )
    db.executemany(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, source_type,"
        " created_at) VALUES (?, 'PRV-0001', ?, ?, ?, 1, 'register', ?)",
        [(f"SRC-{i:05d}", f"Register {i}", f"leg. {i}", NOW, NOW) for i in range(1025)],
    )
    db.executemany(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        [(p, p, NOW) for p in people],
    )
    claims = []
    roles = []
    for index in range(512):
        claim_id = f"CLM-{index:06d}"
        claims.append(
            (claim_id, ClaimType.PARENT_CHILD.value, people[index], ClaimStatus.PROVEN.value)
        )
        roles.append((claim_id, people[index], str(LineageRole.CHILD)))
        roles.append((claim_id, people[2 * index + 1], str(LineageRole.FATHER)))
        roles.append((claim_id, people[2 * index + 2], str(LineageRole.MOTHER)))
    for index, person_id in enumerate(people):
        claims.append(
            (f"CLM-B{index:06d}", ClaimType.BIRTH.value, person_id, ClaimStatus.PROVEN.value)
        )
    db.executemany(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, score, band, event_date,"
        " created_at) VALUES (?, ?, ?, ?, 96, ?, ?, ?)",
        [
            (claim_id, claim_type, subject, status, ConfidenceBand.PROVEN.value,
             f"18{index % 100:02d}-03-12", NOW)
            for index, (claim_id, claim_type, subject, status) in enumerate(claims)
        ],
    )
    db.executemany("INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)", roles)
    db.executemany(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at,"
        " segment_ids_json) VALUES (?, ?, 'birth_date', ?, ?, '[]')",
        [(f"EV-{i:06d}", f"SRC-{i:05d}", f"baptism of {people[i]}", NOW) for i in range(1025)],
    )
    db.executemany(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at)"
        " VALUES (?, ?, 3, ?)",
        [(f"CLM-B{i:06d}", f"EV-{i:06d}", NOW) for i in range(1025)],
    )
    db.execute(
        "INSERT INTO contradiction (id, subject_kind, subject_id, field_name, explanation,"
        " severity, created_at) VALUES (?, 'claim', 'CLM-B000000', 'birth date', ?,"
        " 'major', ?)",
        ("CTR-000001", "two documents give two birth dates", NOW),
    )
    db.executemany(
        "INSERT INTO contradiction_side (contradiction_id, side, assertion, evidence_id, claim_id)"
        " VALUES (?, ?, ?, ?, ?)",
        [
            ("CTR-000001", 1, "12 March 1884", "EV-000000", "CLM-B000000"),
            ("CTR-000001", 2, "1884", "EV-000001", "CLM-B000001"),
        ],
    )

#: Ten generations of a binary pedigree is 2047 nodes, so the page reads at the 500-node cap.
CAPPED = TreeRead(generations=10)
load_person_page(db, people[0], CAPPED)
samples = []
for _ in range(30):
    started = time.perf_counter()
    page = load_person_page(db, people[0], CAPPED)
    samples.append((time.perf_counter() - started) * 1000)

samples.sort()
print(
    json.dumps(
        {
            "nodes": len(page.tree.nodes),
            "timeline_entries": len(page.timeline.entries),
            "p50": samples[len(samples) // 2],
            "p95": samples[int(0.95 * (len(samples) - 1))],
            "max": samples[-1],
        }
    )
)
db.close()
"""


def test_a_500_node_person_page_reads_inside_spec_13_s_200_ms(tmp_path: Path) -> None:
    """SPEC §13: the deterministic read -- person, timeline, tree -- p95 under 200 ms.

    The person page is the read a click performs: spine, tree, chronology and conflicts assembled
    together. Asserting the budget on the assembled page, rather than on the tree alone, is what
    makes the row meaningful, because the page is what the researcher actually waits on.
    """
    probe = tmp_path / "person_page_probe.py"
    probe.write_text(PERSON_PAGE_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [sys.executable, str(probe), str(tmp_path / "person_page_scale.db")],
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(outcome.stdout)

    assert stats["nodes"] == 500, "the page must be at the tree cap the target names"
    assert stats["timeline_entries"] > 0, "a page with no chronology is not the read §13 describes"
    assert stats["p95"] < 200.0, f"p95 person-page read took {stats['p95']:.2f} ms"
    print(f"[perf:13-person-page] {outcome.stdout.strip()}")


#: The corpus is the file the tool itself writes: a database seeded with 30,000 people, their
#: parentage claims and their extracts, exported through the shipped writer. That is the shape a
#: MyHeritage file actually has -- individuals, families, inline sources and media -- rather than a
#: hand-written stub the importer would wave through as unknown tags.
IMPORT_PROBE: str = """
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from genealogy_pro.app.export_view import write_export
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

NOW = datetime(2026, 11, 2, 0, 0, tzinfo=UTC)
STAMP = NOW.isoformat()
PEOPLE = 30_000
FAMILIES = 10_000

source = Path(sys.argv[1])
target = Path(sys.argv[2])
init_database(source)
db = connect(source)
db.row_factory = sqlite3.Row
with db:
    db.execute("BEGIN IMMEDIATE")  # isolation_level=None: with db alone does not open one
    db.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        ("PRV-0001", "MyHeritage", "trees", STAMP),
    )
    db.executemany(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, source_type,"
        " created_at) VALUES (?, 'PRV-0001', ?, ?, ?, 1, 'register', ?)",
        [(f"SRC-{i:05d}", f"Parish register {i}", f"leg. {i}", STAMP, STAMP) for i in range(2000)],
    )
    db.executemany(
        "INSERT INTO person (id, normalized_name, given_name, surname, birth_year, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [
            (f"PER-{i:08d}", f"Surname {i % 50}, Given {i % 100}", f"Given {i % 100}",
             f"Surname {i % 50}", 1800 + i % 120, STAMP)
            for i in range(PEOPLE)
        ],
    )
    db.executemany(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, event_date, created_at)"
        " VALUES (?, 'birth', ?, 'hypothesis', ?, ?)",
        [(f"CLM-{i:08d}", f"PER-{i:08d}", f"18{ i % 100:02d}", STAMP) for i in range(PEOPLE)],
    )
    db.executemany(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at,"
        " segment_ids_json) VALUES (?, ?, 'birth_date', ?, ?, '[]')",
        [(f"EV-{i:08d}", f"SRC-{i % 2000:05d}", f"born {i % 100}, person PER-{i:08d}", STAMP)
         for i in range(PEOPLE)],
    )
    db.executemany(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at)"
        " VALUES (?, ?, 3, ?)",
        [(f"CLM-{i:08d}", f"EV-{i:08d}", STAMP) for i in range(PEOPLE)],
    )
    db.executemany(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, created_at)"
        " VALUES (?, 'birth', ?, 'hypothesis', ?)",
        [(f"CLM-F{i:06d}", f"PER-{i * 2:08d}", STAMP) for i in range(FAMILIES)],
    )
    db.execute("COMMIT")
db.close()

gedcom = Path(sys.argv[3])
db = connect(source)
write_export(db, gedcom)
db.close()

data = gedcom.read_bytes()
records = sum(1 for line in data.decode("utf-8-sig").splitlines() if line.startswith("0 @"))

init_database(target)
db = connect(target)
started = time.perf_counter()
heartbeat: list[str] = []
result = import_gedcom(
    db,
    ImportRequest(data=data, file_name="scale.ged", retrieved_at=NOW),
    progress=lambda step: heartbeat.append(f"{step.stage} {step.done}/{step.total}"),
)
elapsed = time.perf_counter() - started
people = db.execute("SELECT COUNT(*) FROM person WHERE tombstoned_at IS NULL").fetchone()[0]
db.close()
print(json.dumps({"bytes": len(data), "records": records, "seconds": elapsed,
                  "errors": result.errors, "aborted": result.aborted, "people": people,
                  "progress_steps": len(heartbeat)}))
"""


def test_a_30_000_record_file_imports_inside_spec_13_s_minute(tmp_path: Path) -> None:
    """SPEC §13: a 30,000-person export imports in under 60 s, with the repair report intact.

    The file is generated by the exporter rather than hand-written, so the clock times the importer
    on the record shapes a real tree produces. 30,000 individuals plus their families, sources and
    extracts is the scale §13 names; the assertion also checks the import actually wrote the people,
    because an import that finishes in a second having written nothing is not a passing benchmark.
    """
    probe = tmp_path / "import_probe.py"
    probe.write_text(IMPORT_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [
            sys.executable,
            str(probe),
            str(tmp_path / "scale_source.db"),
            str(tmp_path / "scale_target.db"),
            str(tmp_path / "scale.ged"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(outcome.stdout)

    assert stats["records"] >= 30_000, "the corpus must be the scale the target is written for"
    assert stats["bytes"] >= 1_000_000, "the target is written against a multi-megabyte file"
    assert stats["seconds"] < 60.0, f"a 30,000-record import took {stats['seconds']:.1f} s"
    assert stats["progress_steps"] > 0, "SPEC §13 asks for progress, not just a finished report"
    assert stats["aborted"] is False
    assert stats["errors"] == 0
    assert stats["people"] == 30_000


#: Chain retrieval is a deterministic read too (§13), and SPEC §4's story is read one conclusion at
#: a time: a click on any conclusion returns the verdict, every witness, the arithmetic and the
#: audit trail. The corpus is a proven binary pedigree — every person has a proven birth claim with
#: its own extract, and half of them are parents in proven lineage claims — so a chain carries a
#: spine, witnesses and components rather than a single row.
CHAIN_PROBE: str = """
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime

from genealogy_pro.domain.enums import ClaimStatus, ClaimType, LineageRole
from genealogy_pro.storage.migrator import init_database

NOW = datetime.now(UTC).isoformat()
init_database(sys.argv[1])
db = sqlite3.connect(sys.argv[1])
db.row_factory = sqlite3.Row

#: A proven binary pedigree: 256 lineage claims each naming a child and two parents, and 512
#: dated birth conclusions. Every claim gets three supports from three different documents, so
#: the chain a click performs has witnesses, components and a spine to walk -- not one row.
with db:
    people = [f"PER-{i:06d}" for i in range(513)]
    db.execute(
        "INSERT INTO provider (id, name, kind, created_at) VALUES (?, ?, ?, ?)",
        ("PRV-0001", "Parish archive", "records", NOW),
    )
    db.executemany(
        "INSERT INTO source (id, provider_id, title, citation, retrieved_at, tier, source_type,"
        " created_at) VALUES (?, 'PRV-0001', ?, ?, ?, 1, 'register', ?)",
        [(f"SRC-{i:05d}", f"Register {i}", f"leg. {i}", NOW, NOW) for i in range(513)],
    )
    db.executemany(
        "INSERT INTO person (id, normalized_name, created_at) VALUES (?, ?, ?)",
        [(person, person, NOW) for person in people],
    )
    db.executemany(
        "INSERT INTO evidence (id, source_id, evidence_type, extracted_text, created_at,"
        " segment_ids_json) VALUES (?, ?, 'birth_date', ?, ?, '[]')",
        [(f"EV-{i:06d}", f"SRC-{i:05d}", f"baptism of {people[i]}", NOW) for i in range(513)],
    )
    lineage, roles, supports = [], [], []
    for index in range(256):
        claim_id = f"CLM-{index:06d}"
        lineage.append(
            (claim_id, people[index], ClaimType.PARENT_CHILD.value, ClaimStatus.HYPOTHESIS.value)
        )
        roles.append((claim_id, people[index], str(LineageRole.CHILD)))
        roles.append((claim_id, people[2 * index + 1], str(LineageRole.FATHER)))
        roles.append((claim_id, people[2 * index + 2], str(LineageRole.MOTHER)))
        for offset in (index, (index + 7) % 513, (index + 13) % 513):
            supports.append((claim_id, f"EV-{offset:06d}", NOW))
    for index, person in enumerate(people):
        claim_id = f"CLM-B{index:06d}"
        lineage.append((claim_id, person, ClaimType.BIRTH.value, ClaimStatus.HYPOTHESIS.value))
        for offset in (index, (index + 11) % 513, (index + 23) % 513):
            supports.append((claim_id, f"EV-{offset:06d}", NOW))
    db.executemany(
        "INSERT INTO claim (id, claim_type, subject_person_id, status, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        [(claim_id, claim_type, subject, status, NOW)
         for claim_id, subject, claim_type, status in lineage],
    )
    db.executemany("INSERT INTO claim_role (claim_id, person_id, role) VALUES (?, ?, ?)", roles)
    db.executemany(
        "INSERT INTO claim_support (claim_id, evidence_id, quality, created_at)"
        " VALUES (?, ?, 3, ?)",
        supports,
    )

#: Score every claim through the shipped seam, so the chain reads numbers the product produced
#: rather than seeded ones.
from genealogy_pro.evidence.rescoring import rescore_live_claims

rescore_live_claims(db, reason="seeded for the chain budget")

from genealogy_pro.app.chain_view import load_chain

targets = [f"CLM-B{index:06d}" for index in range(200)]
load_chain(db, targets[0])  # warm the query plan before timing
samples, witnesses, components = [], 0, 0
for claim_id in targets:
    started = time.perf_counter()
    chain = load_chain(db, claim_id)
    samples.append((time.perf_counter() - started) * 1000)
    if chain is None:
        raise SystemExit(f"no chain for a live claim: {claim_id}")
    witnesses = max(witnesses, len(chain.witnesses))
    components = max(components, len(chain.calculation))
samples.sort()
print(json.dumps({
    "chains": len(samples),
    "max_witnesses": witnesses,
    "max_components": components,
    "p50": samples[len(samples) // 2],
    "p95": samples[int(0.95 * (len(samples) - 1))],
    "max": samples[-1],
}))
db.close()
"""


def test_reading_two_hundred_explainability_chains_stays_inside_the_read_budget(
    tmp_path: Path,
) -> None:
    """SPEC §13: the chain a conclusion click performs is a deterministic read under 200 ms p95.

    Chain retrieval assembles the verdict, every witness, the five components and the whole
    audit trail from rows, so it is exactly the read §13 budgets. It is timed separately from
    the person page because a chain walks the provenance log back to its first entry: a page
    can stay fast while a chain read regresses, and the story a researcher clicks on is the chain.
    """
    probe = tmp_path / "chain_probe.py"
    probe.write_text(CHAIN_PROBE, encoding="utf-8")
    outcome = subprocess.run(
        [sys.executable, str(probe), str(tmp_path / "chain_budget.db")],
        capture_output=True,
        text=True,
        check=True,
    )
    stats = json.loads(outcome.stdout)

    assert stats["chains"] == 200
    assert stats["max_components"] == 5, (
        "a chain that shows fewer than five components is not explainable"
    )
    assert stats["max_witnesses"] >= 1, "the corpus must give the chain something to cite"
    assert stats["p95"] < 200.0, f"p95 chain read took {stats['p95']:.2f} ms"
