"""Arrival records: a results table read row by row, and only the rows that belong to one person.

The CEMLA page is the real shape the parser has to survive: controls above the table, a header line
with a trailing tab, one passenger line, and a result count below. The person in the fixture is
invented, so nothing here is a real passenger.
"""

from __future__ import annotations

from pathlib import Path

from genealogy_pro.review.arrivals import parse_arrivals

CEMLA = Path("tests/fixtures/arrivals/cemla.txt")


def _cemla_text() -> str:
    return CEMLA.read_text(encoding="utf-8")


def test_a_tab_table_is_read() -> None:
    text = (
        "Nombre\tEdad\tBarco\tFecha de Arribo\tDestino\n"
        "MANUEL FERREIRO\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires\n"
    )

    parsed = parse_arrivals(text)

    assert len(parsed.rows) == 1
    row = parsed.rows[0]
    assert row.name == "MANUEL FERREIRO"
    assert row.age == "19"
    assert row.ship == "CONTE GRANDE"
    assert row.arrival_date == "1950/05/28"
    assert row.destination == "Buenos Aires"


def test_a_semicolon_table_is_read() -> None:
    text = "Apellido;Nombre;Edad;Buque\nFERREIRO;MANUEL;19;CONTE GRANDE\n"

    parsed = parse_arrivals(text)

    assert len(parsed.rows) == 1
    assert parsed.rows[0].name == "MANUEL FERREIRO"
    assert parsed.rows[0].ship == "CONTE GRANDE"


def test_a_comma_table_is_read() -> None:
    text = "Name,Age,Ship,Arrival Date\nMANUEL FERREIRO,19,CONTE GRANDE,1950-05-28\n"

    parsed = parse_arrivals(text)

    assert len(parsed.rows) == 1
    assert parsed.rows[0].name == "MANUEL FERREIRO"
    assert parsed.rows[0].age == "19"
    assert parsed.rows[0].ship == "CONTE GRANDE"
    assert parsed.rows[0].arrival_date == "1950-05-28"


def test_split_surname_and_given_name_columns_are_joined() -> None:
    text = "Apellido\tNombre\tEdad\tBarco\nFERREIRO\tMANUEL\t19\tCONTE GRANDE\n"

    parsed = parse_arrivals(text)

    assert parsed.rows[0].name == "MANUEL FERREIRO"


def test_unknown_columns_are_ignored_but_stay_in_the_quote() -> None:
    text = (
        "Apellido\tNombre\tEstado Civil\tProfesión\tBarco\n"
        "FERREIRO\tMANUEL\tS\tJORNALERO\tCONTE GRANDE\n"
    )

    parsed = parse_arrivals(text)

    row = parsed.rows[0]
    assert row.ship == "CONTE GRANDE"
    assert "JORNALERO" in row.quote
    assert "S" in row.quote


def test_the_cemla_page_is_read_row_by_row() -> None:
    parsed = parse_arrivals(_cemla_text())

    assert len(parsed.rows) == 1
    row = parsed.rows[0]
    assert row.name in {"FERREIRO MANUEL", "MANUEL FERREIRO"}
    assert row.age == "19"
    assert row.birth_place == "PONTEVEDRA"
    assert row.departure_port == "GENOVA"
    assert row.ship == "CONTE GRANDE"
    assert row.arrival_date == "1950/05/28"


def test_the_cemla_page_heading_names_the_destination() -> None:
    parsed = parse_arrivals(_cemla_text())

    assert parsed.rows[0].destination == "Argentina"
    assert parsed.rows[0].heading_quote is not None
    assert "arribos de inmigrantes a la Argentina" in parsed.rows[0].heading_quote


def test_without_the_heading_the_destination_stays_empty() -> None:
    text = "\n".join(
        line for line in _cemla_text().splitlines() if "arribos de inmigrantes" not in line
    )

    parsed = parse_arrivals(text)

    assert len(parsed.rows) == 1
    assert parsed.rows[0].destination is None


def test_a_puerto_column_is_a_departure_port_not_a_destination() -> None:
    parsed = parse_arrivals(_cemla_text())

    row = parsed.rows[0]
    assert row.departure_port == "GENOVA"
    assert row.destination == "Argentina"  # from the heading, never from the Puerto column


def test_a_birth_place_is_not_an_origin() -> None:
    parsed = parse_arrivals(_cemla_text())

    row = parsed.rows[0]
    assert row.birth_place == "PONTEVEDRA"
    assert row.origin is None


def test_a_partial_result_count_is_reported() -> None:
    text = _cemla_text().replace("Se obtuvieron 1 resultados", "Se obtuvieron 12 resultados")

    parsed = parse_arrivals(text)

    assert parsed.stated_total == 12
    assert len(parsed.rows) == 1


def test_prose_is_not_mistaken_for_a_table() -> None:
    parsed = parse_arrivals("Manuel Ferreiro, natural de Pontevedra, llegó a Buenos Aires en 1950.")

    assert parsed.rows == ()
    assert parsed.reason is not None


# --- which rows are proposed -------------------------------------------------------


from genealogy_pro.domain.entities import Person  # noqa: E402
from genealogy_pro.normalization.dates import parse_date  # noqa: E402
from genealogy_pro.review.arrivals import ArrivalContext, plan_arrivals  # noqa: E402

MANUEL = Person(
    id="PER-1", normalized_name="ferreiro, manuel", given_name="Manuel", surname="Ferreiro"
)
CONTEXT = ArrivalContext(source_id="SRC-1", subject_person_id="PER-1")


def _table(*lines: str) -> str:
    header = "Apellido\tNombre\tEdad\tBarco\tFecha de Arribo\tDestino"
    return "\n".join((header, *lines)) + "\n"


def test_other_passengers_are_not_attributed_to_the_person() -> None:
    text = _table(
        "FERREIRO\tMANUEL\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires",
        "GOMEZ\tJUAN\t30\tCONTE GRANDE\t1950/05/28\tBuenos Aires",
        "LOPEZ\tANA\t25\tCONTE GRANDE\t1950/05/28\tBuenos Aires",
    )
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    assert len(report.proposals) == 1
    assert report.proposals[0].subject_person_id == "PER-1"
    not_proposed = [o for o in report.outcomes if o.status == "not_proposed"]
    assert len(not_proposed) == 2
    assert all(o.reason for o in not_proposed)


def test_two_rows_carrying_the_same_name_are_both_uncertain_and_independent() -> None:
    text = _table(
        "FERREIRO\tMANUEL\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires",
        "FERREIRO\tMANUEL\t35\tCONTE GRANDE\t1958/01/02\tBuenos Aires",
    )
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    assert len(report.proposals) == 2
    assert {p.match_status for p in report.proposals} == {"uncertain"}
    assert all(p.match_group_id is None for p in report.proposals)


def test_a_single_rewritten_surname_is_queued_as_uncertain() -> None:
    text = _table("RODRIGUEZ\tMANUEL\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires")
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    assert len(report.proposals) == 1
    assert report.proposals[0].match_status == "uncertain"
    assert report.proposals[0].match_reason


def test_a_row_with_no_ship_date_or_destination_is_not_proposed() -> None:
    text = _table("FERREIRO\tMANUEL\t19\t\t\t")
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    assert report.proposals == ()
    assert "ship" in report.outcomes[0].reason
    assert "arrival date" in report.outcomes[0].reason
    assert "destination" in report.outcomes[0].reason


def test_a_year_first_date_is_stored_readable_and_kept_in_the_extract() -> None:
    text = _table("FERREIRO\tMANUEL\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires")
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    proposal = report.proposals[0]
    assert proposal.event_date == "1950-05-28"
    assert "1950/05/28" in proposal.extracted_text
    assert parse_date(proposal.event_date).__class__.__name__ != "UnparsedDate"


def test_a_birth_year_on_the_page_is_not_an_arrival_date() -> None:
    text = (
        "Nombre\tEdad\tBarco\tFecha de Arribo\tDestino\n"
        "FERREIRO MANUEL\t19\tCONTE GRANDE\t\tBuenos Aires\n"
    )
    parsed = parse_arrivals(text)

    report = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT)

    assert report.proposals == ()
    assert "arrival date" in report.outcomes[0].reason


def test_the_proposal_is_a_migration_with_the_destination_as_its_value() -> None:
    text = _table("FERREIRO\tMANUEL\t19\tCONTE GRANDE\t1950/05/28\tBuenos Aires")
    parsed = parse_arrivals(text)

    proposal = plan_arrivals(parsed.rows, person=MANUEL, context=CONTEXT).proposals[0]

    assert proposal.claim_type == "migration"
    assert proposal.value == "Buenos Aires"
    assert proposal.confidence is None
    assert proposal.model_id == "arrivals-delimited-v1"
