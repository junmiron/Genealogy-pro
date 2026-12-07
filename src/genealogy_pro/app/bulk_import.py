"""Bulk JPG/PNG document intake (v1)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from genealogy_pro.app.bulk_import_extraction import extract_claims
from genealogy_pro.app.bulk_import_matching import (
    ExtractedFact,
    PersonCandidate,
    match_existing_people,
)
from genealogy_pro.domain.entities import ProposedEvidence
from genealogy_pro.domain.enums import ProposalStatus
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.repositories import ProposalRepository

SUPPORTED_SUFFIXES = {".jpg", ".jpeg", ".png"}
SUPPORTED_EXTS = SUPPORTED_SUFFIXES


@dataclass(frozen=True, slots=True)
class BulkImportResult:
    run_id: str
    mode: str
    folder_path: str
    files_discovered: int
    files_processed: int
    proposals_created: int
    unmatched: int
    duplicates_skipped: int
    failed: int
    details: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _insert_run(
    conn: sqlite3.Connection, *, mode: str, subject_person_id: str | None, folder_path: str
) -> str:
    run_id = new_id(IdPrefix.EVENT)
    now = _now()
    conn.execute(
        "INSERT INTO bulk_import_run (id, mode, subject_person_id, folder_path, status, started_at, summary_json, created_at, updated_at) "  # noqa: E501
        "VALUES (?, ?, ?, ?, 'running', ?, '{}', ?, ?)",
        (run_id, mode, subject_person_id, folder_path, now, now, now),
    )
    conn.commit()
    return run_id


def _discover_files(folder: Path) -> list[Path]:
    if not folder.exists() or not folder.is_dir():
        raise ValueError(f"Folder does not exist: {folder}")
    return sorted(
        [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
    )


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    mode: str,
    subject_person_id: str | None,
    folder_path: str,
) -> None:
    now = _now()
    conn.execute(
        "INSERT INTO bulk_import_run (id, mode, subject_person_id, folder_path, status, started_at, "  # noqa: E501
        "summary_json, created_at, updated_at) VALUES (?, ?, ?, ?, 'running', ?, ?, ?, ?)",
        (run_id, mode, subject_person_id, folder_path, now, "{}", now, now),
    )


def _finish_run(
    conn: sqlite3.Connection, run_id: str, *, status: str, summary: dict[str, Any]
) -> None:
    now = _now()
    conn.execute(
        "UPDATE bulk_import_run SET status=?, finished_at=?, summary_json=?, updated_at=? WHERE id=?",  # noqa: E501
        (status, now, json.dumps(summary), now, run_id),
    )
    conn.commit()


def _insert_item(  # noqa: PLR0913
    conn: sqlite3.Connection,
    *,
    run_id: str,
    file_path: str,
    file_hash: str | None,
    status: str,
    match_status: str | None,
    detail: str | None,
    media_id: str | None = None,
) -> None:
    item_id = new_id(IdPrefix.EVENT)
    now = _now()
    conn.execute(
        "INSERT OR REPLACE INTO bulk_import_item (id, run_id, file_path, file_hash, media_id, status, match_status, detail, created_at, updated_at) "  # noqa: E501
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item_id, run_id, file_path, file_hash, media_id, status, match_status, detail, now, now),
    )
    conn.commit()


def _is_duplicate(
    conn: sqlite3.Connection, *, file_hash: str, mode: str, subject_person_id: str | None
) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM bulk_import_item i
        JOIN bulk_import_run r ON r.id = i.run_id
        WHERE i.file_hash = ? AND r.mode = ? AND COALESCE(r.subject_person_id, '') = COALESCE(?, '')
          AND i.status IN ('proposed', 'unmatched', 'skipped_duplicate', 'stored', 'transcribed')
        LIMIT 1
        """,
        (file_hash, mode, subject_person_id),
    ).fetchone()
    return row is not None


def _load_person_candidates(conn: sqlite3.Connection) -> list[PersonCandidate]:
    rows = conn.execute(
        "SELECT id, normalized_name, given_name, surname, birth_year "
        "FROM person WHERE tombstoned_at IS NULL"
    ).fetchall()
    candidates: list[PersonCandidate] = []
    for row in rows:
        display = " ".join(part for part in [row["given_name"], row["surname"]] if part) or str(
            row["normalized_name"]
        )
        candidates.append(
            PersonCandidate(
                person_id=str(row["id"]),
                normalized_name=display,
                birth_year=row["birth_year"],
                places=(),
                dates=(),
            )
        )
    return candidates


def re_search_year(text: str) -> int | None:
    match = re.search(r"\b(1[6-9]\d{2}|20\d{2})\b", text)
    return int(match.group(1)) if match else None


def re_search_name(text: str) -> str | None:
    match = re.search(r"(?:nombre|name)\s*[:\-]\s*([A-Za-zÀ-ÿ' .-]{3,})", text, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _build_proposal(  # noqa: PLR0913
    conn: sqlite3.Connection,
    *,
    person_id: str,
    source_id: str,
    media_id: str,
    claim_type: str,
    value: str | None,
    event_date: str | None,
    extracted_text: str,
    batch_run_id: str,
    match_group_id: str | None,
    match_status: str,
    match_reason: str,
) -> str:
    proposal = ProposedEvidence(
        id=new_id(IdPrefix.PROPOSAL),
        source_id=source_id,
        subject_person_id=person_id,
        claim_type=claim_type,
        extracted_text=(extracted_text[:500] or "Bulk import extracted text"),
        model_id="bulk-import-v1",
        prompt_hash="0" * 64,
        status=ProposalStatus.PENDING,
        value=value or None,
        event_date=event_date or None,
        media_id=media_id,
        transcript_segment_ids=(),
        page_number=None,
        confidence=None,
        decision_note=None,
        result_claim_id=None,
        created_at=datetime.now(UTC),
        decided_at=None,
        batch_run_id=batch_run_id,
        match_group_id=match_group_id,
        match_status=match_status,
        match_reason=match_reason,
    )
    ProposalRepository(conn).record(proposal)
    return proposal.id


def _guess_name(text: str) -> str | None:
    m = re.search(r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,3})\b", text)
    return m.group(1) if m else None


def _guess_year(text: str) -> int | None:
    m = re.search(r"\b([12]\d{3})\b", text)
    return int(m.group(1)) if m else None


def run_bulk_import(  # noqa: PLR0913, PLR0915
    conn: sqlite3.Connection,
    *,
    folder_path: str | Path,
    mode: str,
    subject_person_id: str | None = None,
    media_dir: str | Path | None = None,
    ai_backend: str | None = None,
    ai_base_url: str | None = None,
    model_id: str | None = None,
) -> BulkImportResult:
    """Import JPG/PNG files from a local folder as review proposals."""
    if mode not in {"selected_person", "match_existing"}:
        raise ValueError("mode must be selected_person or match_existing")
    if mode == "selected_person" and not subject_person_id:
        raise ValueError("subject_person_id required for selected_person mode")

    from genealogy_pro.app.document_intake import (  # noqa: PLC0415
        DEFAULT_MEDIA_DIR,
        LocalDocumentIntake,
    )

    root = Path(folder_path)
    run_id = new_id(IdPrefix.EVENT)
    _create_run(
        conn,
        run_id=run_id,
        mode=mode,
        subject_person_id=subject_person_id,
        folder_path=str(root),
    )
    conn.commit()

    files = _discover_files(root)
    processed = proposals_created = unmatched = duplicates = failed = 0
    details: list[dict[str, Any]] = []
    candidates = _load_person_candidates(conn) if mode == "match_existing" else []
    intake = LocalDocumentIntake(
        conn, media_dir=Path(media_dir) if media_dir else DEFAULT_MEDIA_DIR
    )

    for path in files:
        try:
            file_hash = _file_hash(path)
            if _is_duplicate(
                conn, file_hash=file_hash, mode=mode, subject_person_id=subject_person_id
            ):
                duplicates += 1
                _insert_item(
                    conn,
                    run_id=run_id,
                    file_path=str(path),
                    file_hash=file_hash,
                    status="skipped_duplicate",
                    match_status="skipped_duplicate",
                    detail="duplicate by file hash + mode + target person",
                )
                details.append({"file": str(path), "status": "skipped_duplicate"})
                conn.commit()
                continue

            if mode == "selected_person":
                res = intake.ingest_document(
                    path,
                    document_type="certificate",
                    subject_person_id=subject_person_id,
                    title=f"Bulk import: {path.name}",
                    ai_backend=ai_backend,
                    ai_base_url=ai_base_url,
                    model_id=model_id,
                )
                for pid in res.proposal_ids:
                    conn.execute(
                        "UPDATE proposed_evidence SET batch_run_id=?, match_status=?, match_reason=? "  # noqa: E501
                        "WHERE id=?",
                        (run_id, "confident", "selected person mode", pid),
                    )
                conn.commit()
                proposals_created += len(res.proposal_ids)
                processed += 1
                engine = getattr(res, "ai_backend", None)
                detail = f"proposals={len(res.proposal_ids)}" + (
                    f"; engine={engine}" if engine else ""
                )
                _insert_item(
                    conn,
                    run_id=run_id,
                    file_path=str(path),
                    file_hash=file_hash,
                    status="proposed",
                    match_status="confident",
                    detail=detail,
                    media_id=res.media_id,
                )
                details.append(
                    {"file": str(path), "status": "proposed", "proposals": len(res.proposal_ids)}
                )
                continue

            res = intake.ingest_document(
                path,
                document_type="certificate",
                subject_person_id=None,
                title=f"Bulk import: {path.name}",
                ai_backend=ai_backend,
                ai_base_url=ai_base_url,
                model_id=model_id,
            )
            text = res.transcription or ""
            fact = ExtractedFact(
                name=_guess_name(text), birth_year=_guess_year(text), places=(), dates=()
            )
            decision = match_existing_people(fact, candidates)
            if decision.status == "unmatched":
                unmatched += 1
                engine = getattr(res, "ai_backend", None)
                detail = decision.reason + (f"; engine={engine}" if engine else "")
                _insert_item(
                    conn,
                    run_id=run_id,
                    file_path=str(path),
                    file_hash=file_hash,
                    status="unmatched",
                    match_status="unmatched",
                    detail=detail,
                    media_id=res.media_id,
                )
                details.append(
                    {"file": str(path), "status": "unmatched", "reason": decision.reason}
                )
                processed += 1
                conn.commit()
                continue

            group_id = new_id(IdPrefix.EVENT) if decision.status == "ambiguous" else None
            claims = extract_claims(text, default_claim_type="BIRTH")
            for person_id in decision.person_ids:
                for claim in claims:
                    pid = _build_proposal(
                        conn,
                        person_id=person_id,
                        source_id=res.source_id,
                        media_id=res.media_id,
                        claim_type=claim.claim_type,
                        value=claim.value or None,
                        event_date=claim.event_date or None,
                        extracted_text=claim.quote,
                        batch_run_id=run_id,
                        match_group_id=group_id,
                        match_status="uncertain" if decision.status == "ambiguous" else "confident",
                        match_reason=decision.reason,
                    )
                    proposals_created += 1
                    details.append(
                        {
                            "file": str(path),
                            "status": "proposed",
                            "person_id": person_id,
                            "proposal_id": pid,
                            "claim_type": claim.claim_type,
                        }
                    )
            engine = getattr(res, "ai_backend", None)
            detail = (
                f"proposals={len(decision.person_ids) * max(1, len(claims))}; {decision.reason}"
            )
            if engine:
                detail = f"{detail}; engine={engine}"
            _insert_item(
                conn,
                run_id=run_id,
                file_path=str(path),
                file_hash=file_hash,
                status="proposed",
                match_status=decision.status,
                detail=detail,
                media_id=res.media_id,
            )
            processed += 1
            conn.commit()
        except Exception as exc:
            failed += 1
            _insert_item(
                conn,
                run_id=run_id,
                file_path=str(path),
                file_hash=None,
                status="failed",
                match_status=None,
                detail=str(exc),
            )
            details.append({"file": str(path), "status": "failed", "error": str(exc)})
            conn.commit()

    summary = {
        "run_id": run_id,
        "mode": mode,
        "folder_path": str(root),
        "files_discovered": len(files),
        "files_processed": processed,
        "proposals_created": proposals_created,
        "unmatched": unmatched,
        "duplicates_skipped": duplicates,
        "failed": failed,
        "details": details,
    }
    _finish_run(conn, run_id, status="completed", summary=summary)
    conn.commit()
    return BulkImportResult(
        run_id=run_id,
        mode=mode,
        folder_path=str(root),
        files_discovered=len(files),
        files_processed=processed,
        proposals_created=proposals_created,
        unmatched=unmatched,
        duplicates_skipped=duplicates,
        failed=failed,
        details=tuple(details),
    )
