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

from genealogy_pro.ai.arrivals import ARRIVAL_PROMPT_HASH, extract_arrivals
from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.extraction import CitationPackage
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
from genealogy_pro.review.arrivals import (
    ALIAS_HASH,
    ARRIVAL_RECORD_TYPES,
    PARSER_ID,
    ArrivalContext,
    ArrivalRow,
    parse_arrivals,
    plan_arrivals,
)
from genealogy_pro.storage.repositories import (
    PersonRepository,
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
_STRICT_BACKENDS: Final[frozenset[str]] = frozenset({"lmstudio", "strata", "openai"})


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
    #: Arrival records only: the passenger lines read, one reason per line not queued, and the
    #: page's own warning when it stated more results than were read.
    arrival_rows: tuple[str, ...] = ()
    arrival_reasons: tuple[str, ...] = ()
    arrival_warning: str | None = None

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

        #: Migration analysis reads these four source types (migration.MIGRATION_SOURCE_TYPES);
        #: an arrival record stored under its upload label would be invisible to it.
        source_type = (
            "immigration"
            if document_type in {"immigration_record", "immigration_manifest"}
            else document_type
        )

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
            source_type=source_type,
        )
        source_repo.create(source, reason=f"Local document upload: {file_path.name}")

        # 3. Transcribe document (VLM or fallback heuristic extractor)
        is_arrival = document_type in ARRIVAL_RECORD_TYPES
        unreadable: str | None = None
        if is_arrival and raw_text_override is None:
            suffix = file_path.suffix.lower()
            if suffix not in _TEXT_SUFFIXES and suffix not in _IMAGE_SUFFIXES:
                unreadable = (
                    f"the format {suffix or '(none)'} cannot be read as an arrival record; "
                    "paste the results table as text instead"
                )
        if unreadable is not None:
            transcript_text, backend_used, model_used = (unreadable, None, None)
        elif raw_text_override is not None:
            transcript_text, backend_used, model_used = (
                raw_text_override,
                "user-override",
                "manual",
            )
        else:
            transcript_text, backend_used, model_used = self._extract_or_transcribe(
                file_path,
                document_type,
                _AiTarget(ai_backend, ai_base_url, model_id),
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
        arrival_rows: tuple[str, ...] = ()
        arrival_reasons: tuple[str, ...] = ()
        arrival_warning: str | None = None
        if is_arrival:
            (
                proposals_created,
                arrival_rows,
                arrival_reasons,
                arrival_warning,
            ) = self._arrival_proposals(
                transcript_text,
                subject_person_id=subject_person_id,
                source_id=source_id,
                media_id=media_id,
                segment_ids=segment_ids,
                ai=_AiTarget(ai_backend, ai_base_url, model_id),
                unreadable=unreadable,
            )
        elif subject_person_id:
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
            arrival_rows=arrival_rows,
            arrival_reasons=arrival_reasons,
            arrival_warning=arrival_warning,
        )

    def _arrival_proposals(  # noqa: PLR0913 - one corridor with its provenance in one place
        self,
        text: str,
        *,
        subject_person_id: str | None,
        source_id: str,
        media_id: str,
        segment_ids: list[str],
        ai: _AiTarget,
        unreadable: str | None,
    ) -> tuple[list[str], tuple[str, ...], tuple[str, ...], str | None]:
        """Read arrival rows and queue the ones that belong to the selected person."""
        if unreadable is not None:
            return ([], (), (unreadable,), None)
        parsed = parse_arrivals(text)
        rows = parsed.rows
        model_id = PARSER_ID
        prompt_hash = ALIAS_HASH
        reason = parsed.reason
        if not rows:
            rows, model_id, prompt_hash, reason = self._model_arrival_rows(text, ai)
        if not rows:
            return ([], (), (reason or "no arrival row could be read",), None)
        quotes = tuple(row.quote for row in rows)
        person = PersonRepository(self._conn).get(subject_person_id) if subject_person_id else None
        if person is None:
            return (
                [],
                quotes,
                ("no person selected: the rows are reported and nothing is queued",),
                None,
            )
        plan = plan_arrivals(
            rows,
            person=person,
            context=ArrivalContext(
                source_id=source_id,
                subject_person_id=person.id,
                media_id=media_id,
                transcript_segment_ids=tuple(segment_ids),
                model_id=model_id,
                prompt_hash=prompt_hash,
            ),
            stated_total=parsed.stated_total,
        )
        queue = ProposalRepository(
            self._conn,
            actor=ActorKind.AI_SUGGESTION if model_id != PARSER_ID else ActorKind.USER,
        )
        proposal_ids: list[str] = []
        for proposal in plan.proposals:
            queue.record(proposal)
            proposal_ids.append(proposal.id)
        reasons = tuple(
            outcome.reason for outcome in plan.outcomes if outcome.status == "not_proposed"
        )
        return (proposal_ids, quotes, reasons, plan.warning)

    def _model_arrival_rows(
        self, text: str, ai: _AiTarget
    ) -> tuple[tuple[ArrivalRow, ...], str, str, str | None]:
        """Ask a local model to read free text, or say why it cannot."""
        if ai.backend == "none":
            return ((), PARSER_ID, ALIAS_HASH, "free text and no model allowed (backend none)")
        backend = resolve_backend(ai.backend)
        url = ai.base_url or backend.base_url()
        report = backend.probe(url, timeout=10.0)
        if not report.available:
            return (
                (),
                PARSER_ID,
                ALIAS_HASH,
                f"{backend.name} is not reachable at {url}: {report.reason or 'no answer'}",
            )
        model = (ai.model_id or "").strip() or (
            report.models[0].model_id if report.models else None
        )
        if model is None:
            return ((), PARSER_ID, ALIAS_HASH, f"{backend.name} has no model loaded")
        ctx_len = next(
            (
                entry.context_length
                for entry in report.models
                if entry.model_id == model and entry.context_length
            ),
            None,
        )
        try:
            extracted = extract_arrivals(
                ChatClient(HttpTransport(), base_url=report.base_url),
                model=model,
                transcript=text,
                package=CitationPackage.from_text(text),
                budget=transcription_budget(ctx_len),
            )
        except Exception as err:
            return (
                (),
                PARSER_ID,
                ALIAS_HASH,
                f"the model could not read the page ({err.__class__.__name__}: {err})",
            )
        rows = tuple(
            ArrivalRow(
                name=row.name,
                age=row.age,
                origin=row.origin,
                birth_place=row.birth_place,
                departure_port=row.departure_port,
                ship=row.ship,
                arrival_date=row.arrival_date,
                destination=row.destination,
                quote=row.quote,
                heading_quote=row.heading_quote,
            )
            for row in extracted
        )
        return (rows, model, ARRIVAL_PROMPT_HASH, None)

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
