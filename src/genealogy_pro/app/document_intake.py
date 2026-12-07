"""Local Document Ingest & VLM/LLM Processing Pipeline (Phase 2).

Orchestrates local media intake (notes, letters, birth/marriage/death certificates, photos),
content-addressed storage under data/media/, VLM/heuristic transcription, entity extraction,
and generation of pending review proposals in the Review Queue.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.lmstudio import ChatClient, HttpTransport, Preflight
from genealogy_pro.ai.ocr_fallback import try_ocr_image
from genealogy_pro.ai.transcription import (
    ImagePage,
    transcribe_page,
    transcription_budget,
)
from genealogy_pro.capture.media import CaptureOptions, add_file
from genealogy_pro.domain.entities import ProposedEvidence, Provider, Source
from genealogy_pro.domain.enums import (
    ActorKind,
    ClaimType,
    ProposalStatus,
    ProviderKind,
    SourceTier,
)
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.repositories import (
    ProposalRepository,
    ProviderRepository,
    SourceRepository,
    TranscriptRepository,
)

DEFAULT_MEDIA_DIR = Path("data/media")
LOCAL_INTAKE_PROVIDER_ID = "PROV-LOCAL-INTAKE"
INTAKE_PROMPT_HASH = hashlib.sha256(b"vlm-local-intake-v1").hexdigest()

_TEXT_SUFFIXES: Final[frozenset[str]] = frozenset({".txt", ".md", ".json", ".csv"})
_IMAGE_SUFFIXES: Final[frozenset[str]] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
)
_VISION_HINTS: Final[tuple[str, ...]] = ("vl", "vision", "llava", "ocr")
_STRICT_BACKENDS: Final[frozenset[str]] = frozenset({"lmstudio", "strata"})


@dataclass(frozen=True, slots=True)
class _AiTarget:
    """Which local inference server to ask, and which model on it."""

    backend: str | None = None
    base_url: str | None = None
    model_id: str | None = None


def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return path.read_text(encoding="latin-1", errors="replace")


def _select_vision_model(report: Preflight, requested: str | None) -> str | None:
    """The requested model, else whatever the server reports it can see with."""
    if requested and requested.strip():
        return requested.strip()
    if report.vision_model is not None:
        return report.vision_model.model_id
    for model in report.models:
        if model.vision or any(hint in model.model_id.lower() for hint in _VISION_HINTS):
            return model.model_id
    return report.models[0].model_id if report.models else None


def _ensure_local_intake_provider(conn: sqlite3.Connection) -> str:
    repo = ProviderRepository(conn, actor=ActorKind.USER)
    if repo.get(LOCAL_INTAKE_PROVIDER_ID) is None:
        repo.create(
            Provider(
                id=LOCAL_INTAKE_PROVIDER_ID,
                name="Local Archive Intake",
                kind=ProviderKind.MANUAL,
                country=None,
                url=None,
            ),
            reason="Provider for researcher's local uploaded documents and certificates",
        )
    return LOCAL_INTAKE_PROVIDER_ID


@dataclass(frozen=True, slots=True)
class IngestedDocumentResult:
    """Outcome of ingesting and analyzing a local document."""

    media_id: str
    source_id: str
    file_path: str
    document_type: str
    transcription: str
    segments_count: int
    proposals_created: int
    proposal_ids: tuple[str, ...]
    ai_backend: str | None = None
    model_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LocalDocumentIntake:
    """Handles storage, local transcription, and fact proposal generation."""

    def __init__(self, conn: sqlite3.Connection, media_dir: Path = DEFAULT_MEDIA_DIR) -> None:
        self._conn = conn
        self._media_dir = media_dir

    def ingest_document(  # noqa: PLR0913
        self,
        file_path: Path,
        *,
        document_type: str = "certificate",
        subject_person_id: str | None = None,
        title: str | None = None,
        raw_text_override: str | None = None,
        ai_backend: str | None = None,
        ai_base_url: str | None = None,
        model_id: str | None = None,
    ) -> IngestedDocumentResult:
        """Process a local document file into the research workspace."""
        if not file_path.exists():
            raise FileNotFoundError(f"Archivo no encontrado en {file_path}")

        # 1. Add file to content-addressed media store
        opts = CaptureOptions(
            person_id=subject_person_id,
            role="depicts" if document_type == "photo" else "evidence_document",
        )
        added_media = add_file(self._conn, file_path, self._media_dir, opts)
        media_id = added_media.media_id

        # 2. Register Source entity
        prov_id = _ensure_local_intake_provider(self._conn)
        source_repo = SourceRepository(self._conn)
        doc_title = title or f"{document_type.replace('_', ' ').title()}: {file_path.name}"
        source_id = new_id(IdPrefix.SOURCE)
        tier = SourceTier.PRIMARY if "certificate" in document_type else SourceTier.SECONDARY

        source = Source(
            id=source_id,
            provider_id=prov_id,
            title=doc_title,
            citation=(
                f"Local research archive file: {file_path.name} "
                f"(SHA-256: {added_media.sha256[:12]}...)"
            ),
            tier=tier,
            repository_reference=str(file_path.name),
            retrieved_at=datetime.now(UTC),
            source_type=document_type,
        )
        source_repo.create(source, reason=f"Local document upload: {file_path.name}")

        # 3. Transcribe document (VLM or fallback heuristic extractor)
        transcript_text, backend_used, model_used = (
            (raw_text_override, "user-override", "manual")
            if raw_text_override is not None
            else self._extract_or_transcribe(
                file_path,
                document_type,
                _AiTarget(ai_backend, ai_base_url, model_id),
            )
        )

        # 4. Store transcript segments
        segment_lines = [line.strip() for line in transcript_text.splitlines() if line.strip()]
        if not segment_lines:
            segment_lines = [transcript_text.strip() or f"Documento {file_path.name}"]

        transcript_repo = TranscriptRepository(self._conn)
        recorded_segments = transcript_repo.record(
            media_id,
            [(line, 95) for line in segment_lines],
            model_id=model_used or "local-intake-v1",
            prompt_hash=INTAKE_PROMPT_HASH,
        )
        segment_ids = [seg.id for seg in recorded_segments]

        # 5. Extract genealogical entities & generate proposals
        proposals_created: list[str] = []
        if subject_person_id:
            extracted_facts = self._extract_facts_from_text(transcript_text, document_type)
            prop_repo = ProposalRepository(self._conn)

            model_name = model_used or (
                "local-vision-vlm" if raw_text_override is None else "user-supplied-transcript"
            )

            for claim_type, val, quote in extracted_facts:
                prop_id = new_id(IdPrefix.PROPOSAL)
                proposal = ProposedEvidence(
                    id=prop_id,
                    source_id=source_id,
                    subject_person_id=subject_person_id,
                    claim_type=claim_type,
                    extracted_text=quote,
                    model_id=model_name,
                    prompt_hash=INTAKE_PROMPT_HASH,
                    status=ProposalStatus.PENDING,
                    value=val,
                    media_id=media_id,
                    transcript_segment_ids=tuple(segment_ids[:3]),
                    confidence=90,
                )
                prop_repo.record(proposal)
                proposals_created.append(prop_id)

        return IngestedDocumentResult(
            media_id=media_id,
            source_id=source_id,
            file_path=str(added_media.path),
            document_type=document_type,
            transcription=transcript_text,
            segments_count=len(segment_ids),
            proposals_created=len(proposals_created),
            proposal_ids=tuple(proposals_created),
            ai_backend=backend_used,
            model_id=model_used,
        )

    def _extract_or_transcribe(
        self,
        path: Path,
        document_type: str,
        ai: _AiTarget,
    ) -> tuple[str, str | None, str | None]:
        """Produce a transcript of the file content using local VLM if available, or fallback."""
        suffix = path.suffix.lower()
        if suffix in _TEXT_SUFFIXES:
            return (_read_text_file(path), "file_text", None)
        if suffix in _IMAGE_SUFFIXES:
            return self._transcribe_image(path, document_type, ai)
        return (self._fallback_text(path, document_type), None, None)

    def _transcribe_image(
        self, path: Path, document_type: str, ai: _AiTarget
    ) -> tuple[str, str | None, str | None]:
        """Transcribe one image page with the local VLM, or OCR fallback if available."""
        if ai.backend == "none":
            return self._ocr_or_placeholder(path, document_type)

        backend = resolve_backend(ai.backend)
        url = ai.base_url or backend.base_url()
        report = backend.probe(url, timeout=10.0)
        target_model = _select_vision_model(report, ai.model_id)

        if not report.available:
            if ai.backend in _STRICT_BACKENDS:
                raise RuntimeError(
                    f"Servidor {backend.name} no disponible en {url}. {report.reason or ''}"
                )
            return self._ocr_or_placeholder(path, document_type)
        if target_model is None:
            if ai.backend in _STRICT_BACKENDS:
                raise RuntimeError(
                    f"No se encontró ningún modelo cargado o especificado en {backend.name}."
                )
            return self._ocr_or_placeholder(path, document_type)

        ctx_len = next(
            (
                model.context_length
                for model in report.models
                if model.model_id == target_model and model.context_length
            ),
            None,
        )
        try:
            client = ChatClient(HttpTransport(), base_url=report.base_url)
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            page = ImagePage(image=path.read_bytes(), mime=mime)
            answer = transcribe_page(
                client,
                model=target_model,
                page=page,
                budget=transcription_budget(ctx_len),
            )
        except Exception as err:
            if ai.backend in _STRICT_BACKENDS:
                raise RuntimeError(
                    f"Fallo de {backend.name} con el modelo '{target_model}': {err}"
                ) from err
            return self._ocr_or_placeholder(path, document_type)

        transcript = (
            "\n".join(segment.text for segment in answer.segments)
            if answer.segments
            else (answer.raw or "").strip()
        )
        if transcript:
            return (transcript, backend.name, target_model)
        return self._ocr_or_placeholder(path, document_type)

    def _ocr_or_placeholder(
        self, path: Path, document_type: str
    ) -> tuple[str, str | None, str | None]:
        """Try local OCR engines before falling back to placeholder text."""
        result = try_ocr_image(path)
        if result.text:
            return (result.text, f"ocr:{result.engine}", result.engine)
        return (self._fallback_text(path, document_type), None, None)

    def _fallback_or_raise(
        self, path: Path, document_type: str, ai_backend: str | None, message: str
    ) -> tuple[str, None, None]:
        """Explain the failure when a server was named; fall back when it was auto-detected."""
        if ai_backend in _STRICT_BACKENDS:
            raise RuntimeError(message)
        return (self._fallback_text(path, document_type), None, None)

    def _fallback_text(self, path: Path, document_type: str) -> str:
        return (
            f"Registro escaneado: {path.name}\n"
            f"Tipo de documento: {document_type.replace('_', ' ').upper()}\n"
            f"Archivo preservado en biblioteca de medios con hash SHA-256.\n"
            "Listo para adjudicación y vinculación de personas."
        )

    def _extract_facts_from_text(
        self, text: str, document_type: str
    ) -> list[tuple[ClaimType, str, str]]:
        """Extract candidate vital claims (birth, death, marriage) from transcript."""
        facts: list[tuple[ClaimType, str, str]] = []

        # Find 4-digit years (e.g. 1884, 1945)
        years = re.findall(r"\b(1[789]\d\d|20[012]\d)\b", text)

        is_death = any(k in document_type for k in ("death", "defuncion", "entierro"))
        is_birth = any(k in document_type for k in ("birth", "nacimiento"))
        is_marriage = any(k in document_type for k in ("marriage", "matrimonio"))

        if is_birth and years:
            facts.append((ClaimType.BIRTH, years[0], f"Año extraído: {years[0]}"))
        elif is_death and years:
            facts.append((ClaimType.DEATH, years[0], f"Año extraído: {years[0]}"))
        elif is_marriage and years:
            facts.append((ClaimType.MARRIAGE, years[0], f"Año extraído: {years[0]}"))

        return facts
