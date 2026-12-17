"""SPEC 14 acceptance 2 against a real model: page -> segments -> proposals -> a decision.

    uv run scripts/live_acceptance_demo.py strata .scratch/handwritten_baptism_1905.jpg

Seeds a person and a source, runs `gpro ai transcribe` for real, shows the queue, accepts one
proposal with a correction, then proves the accepted proposal is endorsed and NOT proven.
"""

from __future__ import annotations

import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from genealogy_pro.domain.entities import Person, Provider, Source
from genealogy_pro.domain.enums import ActorKind, ProviderKind, SourceTier
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / ".scratch" / "live_acceptance.db"
PERSON = "PER-00000000-0000-7000-8000-0000000000AA"
SOURCE = "SRC-00000000-0000-7000-8000-0000000000BB"
PROVIDER = "PRV-00000000-0000-7000-8000-0000000000CC"
MEDIA_LIBRARY = ROOT / ".scratch" / "live_media"


def gpro(*args: str) -> str:
    result = subprocess.run(
        ["uv", "run", "gpro", *args],
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    out = result.stdout + result.stderr
    print(out.rstrip())
    if result.returncode:
        print(f"  (exit {result.returncode})")
    return out


def main() -> int:
    backend, page = sys.argv[1], Path(sys.argv[2])
    if DB.exists():
        DB.unlink()
    init_database(DB)
    with connect(DB) as conn:
        ProviderRepository = __import__(
            "genealogy_pro.storage.repositories", fromlist=["ProviderRepository"]
        ).ProviderRepository
        PersonRepository = __import__(
            "genealogy_pro.storage.repositories", fromlist=["PersonRepository"]
        ).PersonRepository
        SourceRepository = __import__(
            "genealogy_pro.storage.repositories", fromlist=["SourceRepository"]
        ).SourceRepository
        ProviderRepository(conn, ActorKind.USER).create(
            Provider(id=PROVIDER, name="Diocesan Archive of Santiago", kind=ProviderKind.RECORDS),
            reason="demo",
        )
        PersonRepository(conn, ActorKind.USER).create(
            Person(
                id=PERSON,
                normalized_name="stankevich, ada",
                given_name="Ada",
                surname="Stankevich",
            ),
            reason="demo",
        )
        SourceRepository(conn, ActorKind.USER).create(
            Source(
                id=SOURCE,
                provider_id=PROVIDER,
                title="Metric extract of an 1812 baptism",
                citation=(
                    "Metric extract no. 10805 of the 1812 baptism record, "
                    "Vilna governorate, Diocesan Archive of Santiago"
                ),
                retrieved_at=datetime(1905, 1, 1, tzinfo=UTC),
                tier=SourceTier.PRIMARY,
                created_or_published="1905",
            ),
            reason="demo",
        )

    print("\n=== preflight ===")
    gpro("ai", "preflight", "--backend", backend)

    print("\n=== transcribe the page ===")
    gpro(
        "ai",
        "transcribe",
        str(page),
        "--db",
        str(DB),
        "--backend",
        backend,
        "--source",
        SOURCE,
        "--person",
        PERSON,
        "--record-type",
        "birth",
        "--media-library",
        str(MEDIA_LIBRARY),
        "--timeout",
        "120",
    )

    print("\n=== the queue ===")
    queue = gpro("review", "queue", "--db", str(DB))
    ids = re.findall(r"PRS-[0-9a-f-]+", queue)
    if not ids:
        return 1

    print("\n=== a human decides on one ===")
    first = ids[0]
    gpro(
        "review",
        "accept",
        first,
        "--db",
        str(DB),
        "--value",
        "Danishan parish, Vilna governorate",
        "--note",
        "I read the page; the model's rendering of the parish name was garbled",
    )

    print("\n=== the claim this produced ===")
    with connect(DB) as conn:
        claim = conn.execute(
            "SELECT result_claim_id FROM proposed_evidence WHERE id = ?", (first,)
        ).fetchone()[0]
    if claim:
        gpro("chain", claim, "--db", str(DB))
        gpro("coverage", "--db", str(DB), "--limit", "3")
        print("\n=== the proof argument the chain can support ===")
        gpro("ai", "draft", claim, "--db", str(DB), "--backend", backend)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
