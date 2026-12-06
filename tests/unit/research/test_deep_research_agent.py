"""Unit tests for DeepResearchAgent."""

from pathlib import Path

from genealogy_pro.ai.lmstudio import ChatResult, ModelCapabilities, Preflight
from genealogy_pro.app.tree_authoring import create_person_canvas
from genealogy_pro.research import agent as agent_module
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


def test_investigate_person_asks_the_model_the_researcher_named(
    tmp_path: Path, monkeypatch
) -> None:
    """A named model wins over auto-detection, and its context sets the prompt budget."""
    db_path = tmp_path / "test.db"
    init_database(db_path)
    conn = connect(db_path)
    person = create_person_canvas(conn, given_name="Arnoldo", surname="Miron", sex="M")

    asked: list[str] = []
    budgets: list[object] = []

    class FakeClient:
        def __init__(self, transport, base_url: str) -> None:
            self._transport = transport
            self._base_url = base_url

        def chat(self, messages, *, model: str, budget, temperature=0.0, timeout=120.0):
            asked.append(model)
            budgets.append(budget)
            return ChatResult(content="Empezar por los censos de 1895.", model=model)

    class FakeBackend:
        name = "lmstudio"

        def base_url(self) -> str:
            return "http://model.invalid"

        def probe(self, root: str, *, transport, timeout: float) -> Preflight:
            return Preflight(
                available=True,
                base_url=root,
                models=(
                    ModelCapabilities(
                        model_id="loaded-by-default",
                        loaded=True,
                        context_length=2048,
                        vision=False,
                        embeddings=False,
                    ),
                    ModelCapabilities(
                        model_id="chosen-model",
                        loaded=True,
                        context_length=8192,
                        vision=False,
                        embeddings=False,
                    ),
                ),
            )

    monkeypatch.setattr(agent_module, "resolve_backend", lambda name: FakeBackend())
    monkeypatch.setattr(agent_module, "ChatClient", FakeClient)

    dossier = DeepResearchAgent(conn).investigate_person(
        person.id, ai_backend="lmstudio", model_id="chosen-model"
    )

    assert asked == ["chosen-model"]
    assert dossier.model_used == "chosen-model"
    assert dossier.backend_used == "lmstudio"
    assert dossier.recommended_strategy == "Empezar por los censos de 1895."
    assert budgets[0].context_total == 8192
    assert budgets[0].response_reserve == 350
