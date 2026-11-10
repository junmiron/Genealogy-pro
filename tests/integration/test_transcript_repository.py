"""The one write a vision model is allowed to make, and the guards around it.

`transcript_segment` is a machine's read of a page. It is not research output, so the repository
refuses anything that would make it look like one: an empty transcription, a blank segment, a
confidence outside SPEC §5's 0-100 band scale, or a page that is not in the media library. A
segment whose parent media object does not exist would give the provenance chain a leg pointing at
nothing (SPEC §6 rule 4).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from genealogy_pro.domain.entities import MediaObject
from genealogy_pro.domain.enums import ActorKind
from genealogy_pro.domain.ids import IdPrefix, new_id
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database
from genealogy_pro.storage.repositories import (
    MediaRepository,
    RepositoryError,
    TranscriptRepository,
)


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[object]:
    path = tmp_path / "genealogy.db"
    init_database(path)
    connection = connect(path)
    yield connection
    connection.close()


def _page(connection) -> str:
    """One captured page in the library — the only thing a segment may hang on."""
    media_id = new_id(IdPrefix.MEDIA)
    MediaRepository(connection, ActorKind.USER).create(
        MediaObject(id=media_id, mime_type="image/jpeg", path="page.jpg", sha256="0" * 64),
        reason="fixture page",
    )
    return media_id


def _writer(connection) -> TranscriptRepository:
    return TranscriptRepository(connection, ActorKind.AI_SUGGESTION)


def test_segments_are_recorded_in_reading_order_with_their_own_confidence(conn) -> None:
    page = _page(conn)
    stored = _writer(conn).record(
        page, [("line one", 92), ("line two", 61)], model_id="q2_0", prompt_hash="a" * 64
    )
    assert [segment.text for segment in stored] == ["line one", "line two"]
    assert [segment.confidence for segment in stored] == [92, 61]
    read_back = conn.execute(
        "SELECT text, confidence, model_id, prompt_hash FROM transcript_segment"
    ).fetchall()
    assert [(row[0], row[1], row[2], row[3]) for row in read_back] == [
        ("line one", 92, "q2_0", "a" * 64),
        ("line two", 61, "q2_0", "a" * 64),
    ]


def test_a_page_with_no_segments_is_refused_not_recorded_as_an_empty_read(conn) -> None:
    page = _page(conn)
    with pytest.raises(RepositoryError, match="refuse the page"):
        _writer(conn).record(page, [], model_id="q2_0", prompt_hash="a" * 64)
    assert conn.execute("SELECT count(*) FROM transcript_segment").fetchone()[0] == 0


def test_a_blank_segment_is_refused_because_it_proves_nothing(conn) -> None:
    page = _page(conn)
    with pytest.raises(RepositoryError, match="segment 2 is blank"):
        _writer(conn).record(
            page, [("read", 90), ("   ", 90)], model_id="q2_0", prompt_hash="a" * 64
        )
    assert conn.execute("SELECT count(*) FROM transcript_segment").fetchone()[0] == 0


@pytest.mark.parametrize("confidence", [-1, 101, 1000])
def test_a_confidence_outside_the_band_scale_is_refused(conn, confidence: int) -> None:
    page = _page(conn)
    with pytest.raises(RepositoryError, match=r"outside 0\.\.100"):
        _writer(conn).record(page, [("read", confidence)], model_id="q2_0", prompt_hash="a" * 64)
    assert conn.execute("SELECT count(*) FROM transcript_segment").fetchone()[0] == 0


def test_a_segment_citing_a_page_that_is_not_in_the_library_is_refused(conn) -> None:
    with pytest.raises(RepositoryError, match="not in the library"):
        _writer(conn).record(
            "MED-00000000-0000-7000-8000-000000000099",
            [("read", 90)],
            model_id="q2_0",
            prompt_hash="a" * 64,
        )
    assert conn.execute("SELECT count(*) FROM transcript_segment").fetchone()[0] == 0


def test_one_page_gets_one_provenance_event_naming_the_model_and_the_prompt(conn) -> None:
    page = _page(conn)
    _writer(conn).record(
        page, [("line one", 92), ("line two", 61)], model_id="q2_0", prompt_hash="b" * 64
    )
    rows = conn.execute(
        "SELECT actor_kind, action, after_json FROM provenance_log "
        "WHERE entity_id = ? AND actor_kind = 'ai_suggestion'",
        (page,),
    ).fetchall()
    assert len(rows) == 1, "the audit trail records the page, not one entry per line"
    assert rows[0][1] == "created"
    detail = rows[0][2]
    assert "q2_0" in detail and "b" * 64 in detail and '"segments":2' in detail
