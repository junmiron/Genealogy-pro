"""API router for Local Document Intake & VLM Extraction (Phase 2)."""

from __future__ import annotations

import base64
import contextlib
import sqlite3
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from genealogy_pro.app.bulk_import import run_bulk_import
from genealogy_pro.app.deps import get_connection
from genealogy_pro.app.document_intake import LocalDocumentIntake
from genealogy_pro.app.schemas import (
    BulkImportRequest,
    BulkImportResponse,
    DocumentIntakeRequest,
    DocumentIntakeResponse,
)
from genealogy_pro.review.arrivals import ARRIVAL_RECORD_TYPES
from genealogy_pro.storage.workspace import WorkspaceCatalog

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


def build_document_intake_router() -> APIRouter:  # noqa: PLR0915
    router = APIRouter(prefix="/api/intake", tags=["document-intake"])

    @router.post("/document", response_model=DocumentIntakeResponse)
    def ingest_document(payload: DocumentIntakeRequest, conn: Database) -> DocumentIntakeResponse:
        """Process a local certificate, letter, note, or photo into the workspace."""
        staged_dir: Path | None = None
        staged_file: Path | None = None

        if payload.file_content_base64:
            raw_b64 = payload.file_content_base64.strip()
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                file_bytes = base64.b64decode(raw_b64)
            except Exception as b64_err:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Contenido base64 inválido: {b64_err}",
                ) from b64_err

            if not file_bytes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="El archivo seleccionado está vacío.",
                )

            raw_name = payload.file_name or "documento_adjunto.jpg"
            safe_name = Path(raw_name).name or "documento_adjunto.jpg"
            staged_dir = Path("data/media/.staging") / uuid.uuid4().hex[:10]
            staged_dir.mkdir(parents=True, exist_ok=True)
            staged_file = staged_dir / safe_name
            staged_file.write_bytes(file_bytes)
            target_path = staged_file
        elif payload.raw_text and payload.document_type in ARRIVAL_RECORD_TYPES:
            #: A pasted results table has no file to upload; staging it as text keeps one media
            #: and source path for both ways in (design decision 7).
            staged_dir = Path("data/media/.staging") / uuid.uuid4().hex[:10]
            staged_dir.mkdir(parents=True, exist_ok=True)
            staged_file = staged_dir / "arrival_record.txt"
            staged_file.write_text(payload.raw_text, encoding="utf-8")
            target_path = staged_file
        elif payload.file_path:
            clean_path = payload.file_path.strip().strip('"').strip("'")
            target_path = Path(clean_path)
            if not target_path.exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=(
                        f"No se encontró el archivo en {clean_path}. "
                        "Verifique la ruta o utilice el explorador de archivos para "
                        "cargarlo directamente."
                    ),
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Debe seleccionar un archivo con el explorador o indicar una ruta local.",
            )

        intake = LocalDocumentIntake(conn)
        try:
            res = intake.ingest_document(
                target_path,
                document_type=payload.document_type,
                subject_person_id=payload.subject_person_id,
                title=payload.title,
                raw_text_override=payload.raw_text,
                ai_backend=payload.ai_backend,
                ai_base_url=payload.ai_base_url,
                model_id=payload.model_id,
            )
        except Exception as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        finally:
            if staged_file is not None:
                staged_file.unlink(missing_ok=True)
            if staged_dir is not None:
                with contextlib.suppress(OSError):
                    staged_dir.rmdir()

        return DocumentIntakeResponse(
            media_id=res.media_id,
            source_id=res.source_id,
            file_path=res.file_path,
            document_type=res.document_type,
            transcription=res.transcription,
            segments_count=res.segments_count,
            proposals_created=res.proposals_created,
            proposal_ids=list(res.proposal_ids),
            ai_backend=res.ai_backend,
            model_id=res.model_id,
            arrival_rows=list(res.arrival_rows),
            arrival_reasons=list(res.arrival_reasons),
            arrival_warning=res.arrival_warning,
        )

    @router.post("/bulk-import", response_model=BulkImportResponse)
    def bulk_import(payload: BulkImportRequest, conn: Database) -> BulkImportResponse:
        """Run bulk JPG/PNG import from a local folder."""
        try:
            media_dir = Path(WorkspaceCatalog().get_active_tree().media_dir)
        except Exception:
            media_dir = Path("data/media")
        try:
            result = run_bulk_import(
                conn,
                folder_path=payload.folder_path,
                mode=payload.mode,
                subject_person_id=payload.subject_person_id,
                media_dir=media_dir,
                ai_backend=payload.ai_backend,
                ai_base_url=payload.ai_base_url,
                model_id=payload.model_id,
            )
        except Exception as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        return BulkImportResponse(**result.to_dict())

    return router
