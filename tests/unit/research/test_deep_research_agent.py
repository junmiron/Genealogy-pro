"""Unit tests for DeepResearchAgent."""

from pathlib import Path

from genealogy_pro.app.tree_authoring import create_person_canvas
from genealogy_pro.research.agent import DeepResearchAgent
from genealogy_pro.storage.engine import connect
from genealogy_pro.storage.migrator import init_database


def test_deep_research_agent_investigate(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)

    # Person with missing birth & death
    person = create_person_canvas(
        conn,
        given_name="Arnoldo",
        surname="Miron",
        sex="M",
    )

    agent = DeepResearchAgent(conn)
    dossier = agent.investigate_person(person.id, focus_country="AR")

    assert dossier.person_id == person.id
    assert "Arnoldo" in dossier.person_name
    assert "Miron" in dossier.person_name
    assert len(dossier.identified_gaps) >= 1
    assert any("nacimiento" in g for g in dossier.identified_gaps)

    # Leads should prioritize civil and immigration registers
    assert len(dossier.leads) >= 2
    top_lead = dossier.leads[0]
    assert top_lead.country == "AR"
    assert "Miron" in top_lead.search_url
