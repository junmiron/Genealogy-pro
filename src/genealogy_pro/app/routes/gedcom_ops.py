"""API routes for GEDCOM import, inspection and export management in the Web UI."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from genealogy_pro.app.deps import get_connection
from genealogy_pro.gedcom.importer import ImportRequest, import_gedcom
from genealogy_pro.gedcom.parse.records import parse
from genealogy_pro.gedcom.tokenizer import tokenize

Database = Annotated[sqlite3.Connection, Depends(get_connection)]


class GedcomInspectRequest(BaseModel):
    file_path: str | None = Field(default=None, description="Local path to .ged file on host")
    gedcom_content: str | None = Field(default=None, description="Raw GEDCOM string content")


class GedcomImportRequest(BaseModel):
    file_path: str | None = Field(default=None, description="Local path to .ged file on host")
    gedcom_content: str | None = Field(default=None, description="Raw GEDCOM string content")
    file_name: str = Field(default="uploaded_tree.ged", description="Filename reference")
    dry_run: bool = Field(
        default=False,
        description="Whether to simulate import without committing",
    )


class FindingModel(BaseModel):
    code: str
    severity: str
    message: str
    line_no: int | None = None
    detail: str = ""


class GapModel(BaseModel):
    record_id: str | None = None
    line_no: int | None = None
    name: str | None = None
    gaps: list[str] = Field(default_factory=list)
    advice: list[str] = Field(default_factory=list)


class GedcomOperationResponse(BaseModel):
    success: bool
    file_name: str
    aborted: bool
    dry_run: bool
    total_persons: int
    total_families: int
    total_sources: int
    created_counts: dict[str, int]
    updated_counts: dict[str, int]
    reused_counts: dict[str, int]
    findings: list[FindingModel]
    error_count: int
    warning_count: int
    gaps: list[GapModel]


def _read_bytes(file_path: str | None, gedcom_content: str | None) -> tuple[bytes, str]:
    if file_path:
        path = Path(file_path.strip())
        if not path.is_file():
            msg = f"El archivo local no existe o no es accesible: {path}"
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        try:
            return path.read_bytes(), path.name
        except OSError as exc:
            msg = f"No se pudo leer el archivo local: {exc}"
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg) from exc

    if gedcom_content is not None and gedcom_content.strip():
        return gedcom_content.encode("utf-8"), "uploaded_tree.ged"

    msg = (
        "Debe proporcionar una ruta local (file_path) "
        "o el contenido del archivo GEDCOM (gedcom_content)."
    )
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)


def build_gedcom_ops_router() -> APIRouter:
    router = APIRouter(prefix="/api/gedcom", tags=["gedcom"])

    @router.post("/inspect", response_model=GedcomOperationResponse)
    def inspect_gedcom(payload: GedcomInspectRequest) -> GedcomOperationResponse:
        """Inspect a GEDCOM file, parsing structure, findings and gaps without database writes."""
        data, name = _read_bytes(payload.file_path, payload.gedcom_content)
        parsed = parse(tokenize(data))
        all_findings = list(parsed.findings)

        findings_models = [
            FindingModel(
                code=f.code.value if hasattr(f.code, "value") else str(f.code),
                severity=f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                message=f.message,
                line_no=f.line_no,
                detail=f.detail or "",
            )
            for f in all_findings
        ]

        errors = sum(1 for f in findings_models if f.severity.lower() == "error")
        warnings = sum(1 for f in findings_models if f.severity.lower() == "warning")

        indis = sum(1 for r in parsed.records if r.tag == "INDI")
        fams = sum(1 for r in parsed.records if r.tag == "FAM")
        sours = sum(1 for r in parsed.records if r.tag == "SOUR")

        return GedcomOperationResponse(
            success=errors == 0,
            file_name=name,
            aborted=False,
            dry_run=True,
            total_persons=indis,
            total_families=fams,
            total_sources=sours,
            created_counts={"person": indis, "family": fams, "source": sours},
            updated_counts={},
            reused_counts={},
            findings=findings_models,
            error_count=errors,
            warning_count=warnings,
            gaps=[],
        )

    @router.post("/import", response_model=GedcomOperationResponse)
    def import_gedcom_endpoint(
        payload: GedcomImportRequest,
        conn: Database,
    ) -> GedcomOperationResponse:
        """Import a GEDCOM file into the active database with full transactional safety."""
        data, name = _read_bytes(payload.file_path, payload.gedcom_content)
        final_name = payload.file_name if payload.file_name != "uploaded_tree.ged" else name

        try:
            result = import_gedcom(
                conn,
                ImportRequest(
                    data=data,
                    file_name=final_name,
                    dry_run=payload.dry_run,
                ),
            )
        except Exception as exc:
            msg = f"Error durante la importación GEDCOM: {exc}"
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg) from exc

        findings_models = [
            FindingModel(
                code=f.code.value if hasattr(f.code, "value") else str(f.code),
                severity=f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                message=f.message,
                line_no=f.line_no,
                detail=f.detail or "",
            )
            for f in result.findings
        ]

        created = {k: v.created for k, v in result.counts.items()}
        updated = {k: v.updated for k, v in result.counts.items()}
        reused = {k: v.reused for k, v in result.counts.items()}

        gap_models = [
            GapModel(
                record_id=g.record_id,
                line_no=g.line_no,
                name=g.name,
                gaps=list(g.gaps),
                advice=list(g.advice),
            )
            for g in result.gaps
        ]

        return GedcomOperationResponse(
            success=not result.aborted and result.errors == 0,
            file_name=final_name,
            aborted=result.aborted,
            dry_run=result.dry_run,
            total_persons=created.get("person", 0) + updated.get("person", 0),
            total_families=created.get("claim", 0),
            total_sources=created.get("source", 0),
            created_counts=created,
            updated_counts=updated,
            reused_counts=reused,
            findings=findings_models,
            error_count=result.errors,
            warning_count=result.warnings,
            gaps=gap_models,
        )

    return router
