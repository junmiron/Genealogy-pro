"""Everything the database holds about one person, in a form they can carry (Task 2.1, SPEC §14
acceptance 3).

GDPR Article 15 is a right of access, and Article 20 a right to a portable copy. Practically that
means one command that answers "what do you know about me?" completely: the person row, every
conclusion about them, every extract quoted for those conclusions, the documents behind those
extracts, the media and its transcripts, the name variants, the filed contradictions, the identity
keys other trees use for them, and the whole audit trail that touches them.

Three choices are what make this an export rather than a dump:

* **Retired rows are included.** A tombstoned person or a rejected conclusion is still a row the
  database holds, and a subject-access request asks what the controller *holds*, not what it
  currently believes. Each row carries its own `tombstoned_at` or `removed_at`, so the difference
  between "this is the record" and "this is what somebody decided against" is in the file, not in
  the researcher's memory (SPEC §12: nothing is truly deleted).
* **Order is fixed.** Every query is ordered by id or by log sequence. The same database
  produces the
  same bytes on the second run as on the first, which is what makes the file a golden-file fixture
  instead of a snapshot that changes every time it is printed.
* **Nothing is paraphrased.** The dossier is a copy of stored columns. It does not score, summarise
  or infer, because an export that adds interpretation is no longer the data the controller holds.

The JSON this module produces is the same bytes the API route returns, so a download and a terminal
print cannot disagree about a person's records.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from dataclasses import dataclass
from typing import Final

from genealogy_pro.domain.ids import IdPrefix
from genealogy_pro.storage.repositories import RecordNotFoundError

#: The claims that name this person, as subject or as a role. Written once and reused by every
#: section, so no section can quietly answer a narrower question than the others.
_PERSON_CLAIMS: Final[str] = """
    SELECT id FROM claim
     WHERE subject_person_id = :person
        OR id IN (SELECT claim_id FROM claim_role WHERE person_id = :person)
"""

_PERSON_PERSON_SQL: Final[str] = "SELECT * FROM person WHERE id = :person"

_PERSON_CLAIMS_SQL: Final[str] = f"""
SELECT id, claim_type, subject_person_id, status, value, event_date, place_id, score, band,
       policy_version, created_at, updated_at, tombstoned_at
  FROM claim
 WHERE id IN ({_PERSON_CLAIMS})
 ORDER BY id
"""

_PERSON_ROLES_SQL: Final[str] = f"""
SELECT r.claim_id, r.person_id, r.role
  FROM claim_role r
 WHERE r.claim_id IN ({_PERSON_CLAIMS})
 ORDER BY r.claim_id, r.person_id, r.role
"""

_PERSON_SUPPORT_SQL: Final[str] = f"""
SELECT cs.id AS support_id, cs.claim_id, cs.quality, cs.analysis_note, cs.created_at, cs.removed_at,
       e.id AS evidence_id, e.source_id, e.evidence_type, e.extracted_text, e.confidence,
       e.segment_ids_json, e.created_at AS evidence_created_at,
       e.tombstoned_at AS evidence_retired_at
  FROM claim_support cs
  JOIN evidence e ON e.id = cs.evidence_id
 WHERE cs.claim_id IN ({_PERSON_CLAIMS})
 ORDER BY cs.claim_id, e.id, cs.id
"""

_PERSON_SOURCES_SQL: Final[str] = f"""
SELECT id, provider_id, title, citation, retrieved_at, tier, source_type, repository_reference,
       image_path, url, language, created_at, updated_at, tombstoned_at
  FROM source
 WHERE id IN (SELECT source_id FROM evidence
              WHERE id IN (SELECT evidence_id FROM claim_support
                           WHERE claim_id IN ({_PERSON_CLAIMS})))
 ORDER BY id
"""

_PERSON_MEDIA_SQL: Final[str] = f"""
SELECT m.id, m.path, m.url, m.mime_type, m.sha256, m.captured_at, m.created_at, m.tombstoned_at,
       ml.role, ml.person_id, ml.claim_id
  FROM media_link ml
  JOIN media_object m ON m.id = ml.media_id
 WHERE ml.person_id = :person
    OR ml.claim_id IN ({_PERSON_CLAIMS})
 ORDER BY m.id, ml.role
"""

_PERSON_TRANSCRIPTS_SQL: Final[str] = f"""
SELECT ts.id, ts.media_id, ts.text, ts.confidence, ts.model_id, ts.prompt_hash, ts.created_at
  FROM transcript_segment ts
 WHERE ts.media_id IN (SELECT media_id FROM media_link
                       WHERE person_id = :person
                          OR claim_id IN ({_PERSON_CLAIMS}))
 ORDER BY ts.media_id, ts.id
"""

_PERSON_VARIANTS_SQL: Final[str] = """
SELECT id, person_id, variant_name, kind, source_id, created_at, tombstoned_at
  FROM name_variant
 WHERE person_id = :person
 ORDER BY id
"""

_PERSON_CONTRADICTIONS_SQL: Final[str] = f"""
SELECT id, subject_kind, subject_id, field_name, explanation, severity, resolved_at, created_at,
       tombstoned_at
  FROM contradiction
 WHERE subject_id = :person OR subject_id IN ({_PERSON_CLAIMS})
 ORDER BY id
"""

_PERSON_REFS_SQL: Final[str] = """
SELECT provider_id, tag, value, entity_id
  FROM external_ref
 WHERE entity_id = :person
 ORDER BY provider_id, tag, value
"""

_PERSON_PROVENANCE_SQL: Final[str] = f"""
SELECT seq, id, at, actor_kind, action, entity_id, reason, before_json, after_json
  FROM provenance_log
 WHERE entity_id = :person OR entity_id IN ({_PERSON_CLAIMS})
 ORDER BY seq
"""

#: Section names in the order they are read: who, then what is asserted, then the evidence for it,
#: then the documents, then the audit trail. A dossier printed in a different order reads as a
#: different answer to the same request.
_SECTIONS: Final[tuple[tuple[str, str], ...]] = (
    ("person", _PERSON_PERSON_SQL),
    ("claims", _PERSON_CLAIMS_SQL),
    ("claim_roles", _PERSON_ROLES_SQL),
    ("evidence", _PERSON_SUPPORT_SQL),
    ("sources", _PERSON_SOURCES_SQL),
    ("media", _PERSON_MEDIA_SQL),
    ("transcripts", _PERSON_TRANSCRIPTS_SQL),
    ("name_variants", _PERSON_VARIANTS_SQL),
    ("contradictions", _PERSON_CONTRADICTIONS_SQL),
    ("external_refs", _PERSON_REFS_SQL),
    ("provenance", _PERSON_PROVENANCE_SQL),
)


@dataclass(frozen=True, slots=True)
class PersonDossier:
    """One person's records, section by section, exactly as the database holds them."""

    person_id: str
    sections: tuple[tuple[str, tuple[dict[str, object], ...]], ...]

    @property
    def record_count(self) -> int:
        """Rows across every section: the number the report line prints."""
        return sum(len(rows) for _name, rows in self.sections)

    def as_dict(self) -> dict[str, object]:
        """The dossier as one JSON-ready object, sections in reading order."""
        return {
            "request": "person data export (GDPR Art. 15 / 20)",
            "person_id": self.person_id,
            "sections": {name: list(rows) for name, rows in self.sections},
            "record_count": self.record_count,
        }


def _valid_person_id(candidate: str) -> bool:
    """Is this shaped like a person id at all?

    Checked before the query so a typo gets a message about the id rather than a row-count of zero
    that looks like an empty dossier.
    """
    return candidate.startswith(f"{IdPrefix.PERSON.value}-")


def build_dossier(conn: sqlite3.Connection, person_id: str) -> PersonDossier:
    """Read every section for one person.

    Raises:
        ValueError: the id is not shaped like a person id.
        RecordNotFoundError: no row with that id, live or retired.
    """
    if not _valid_person_id(person_id):
        raise ValueError(f"'{person_id}' is not a person id (expected PER-...)")
    row = conn.execute(_PERSON_PERSON_SQL, {"person": person_id}).fetchone()
    if row is None:
        raise RecordNotFoundError(f"no person {person_id} in this database")
    return PersonDossier(
        person_id=person_id,
        sections=tuple(
            (name, tuple(dict(item) for item in conn.execute(sql, {"person": person_id})))
            for name, sql in _SECTIONS
        ),
    )


def dossier_json(dossier: PersonDossier) -> str:
    """The dossier as JSON. Sorted keys, no ASCII folding: the same database, the same bytes."""
    return json.dumps(dossier.as_dict(), ensure_ascii=False, indent=2, sort_keys=True)


def dossier_csv(dossier: PersonDossier) -> str:
    """The dossier as one flat `section, id, field, value` table.

    CSV has no nesting, so a dossier with eleven sections of different columns can only be written
    one row per field. That is uglier than JSON and more useful for exactly one audience: a person
    who wants to open the file in a spreadsheet and search every value the tool stored about them.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["section", "record_id", "field", "value"])
    for name, rows in dossier.sections:
        for row in rows:
            record_id = row.get("id") or row.get("seq") or row.get("support_id") or ""
            for field, value in row.items():
                writer.writerow([name, record_id, field, "" if value is None else value])
    return buffer.getvalue()
