from genealogy_pro.app.bulk_import_extraction import extract_claims


def test_extract_birth_date() -> None:
    claims = extract_claims("Certificado de nacimiento: 12/03/1901 Juan Perez")
    assert claims
    assert claims[0].claim_type == "BIRTH"
    assert claims[0].value == "12/03/1901"
