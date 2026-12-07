from genealogy_pro.app.bulk_import_matching import (
    ExtractedFact,
    PersonCandidate,
    match_existing_people,
    normalize_person_name,
)


def test_normalize_person_name_rules() -> None:
    assert normalize_person_name("  José-Pérez  O'Neil. ") == "jose perez o neil"


def test_match_confident_name_and_birth_year() -> None:
    candidates = [
        PersonCandidate("p1", "Maria Gomez", 1901),
        PersonCandidate("p2", "Maria Gomez", 1910),
    ]
    decision = match_existing_people(ExtractedFact("María   Gomez", 1902), candidates)
    assert decision.status == "confident"
    assert decision.person_ids == ("p1",)


def test_match_ambiguous_top2_name_plus_corroborator() -> None:
    candidates = [
        PersonCandidate("p1", "John Smith", None, places=("Paris",)),
        PersonCandidate("p2", "John Smith", None, places=("Paris",)),
        PersonCandidate("p3", "John Smith", None, places=("Rome",)),
    ]
    decision = match_existing_people(
        ExtractedFact("John Smith", 1900, places=("Paris",)), candidates
    )
    assert decision.status == "ambiguous"
    assert decision.person_ids == ("p1", "p2")


def test_match_unmatched_when_name_only() -> None:
    candidates = [PersonCandidate("p1", "John Smith", 1900)]
    decision = match_existing_people(ExtractedFact("John Smith", None), candidates)
    assert decision.status == "unmatched"
