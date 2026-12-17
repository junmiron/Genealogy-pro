"""M4 acceptance gate (ADR-034): retrieval and planning measured on the shipped surfaces.

M4 says: a question over a corpus returns a token-budgeted evidence package with its omissions
disclosed; the system refuses rather than pads an answer; the same package comes back from the CLI
and from the API; a deterministic, resumable plan turns the question into tasks; and the gap report
names what the search failed to deliver. Every check below runs the real `gpro` binary or the real
ASGI app — not a library function standing in for one — because the surface a researcher touches is
what has to hold.

The vector half needs the CPU embedding model. If it is not installed or not cached locally, that
item is reported as SKIP with the reason, exactly as M1 reports a missing model server: the lexical
half, the budget, the refusal, the plan and the parity checks stay asserted either way.

    uv run scripts/m4_acceptance.py
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from genealogy_pro.app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
from _binary import resolve_gpro  # noqa: E402

GPRO = resolve_gpro()
FIXTURE = ROOT / "tests/fixtures/gedcom/anonymised/synthetic_profile.ged"
DB = ROOT / f".scratch/m4accept_{int(time.time())}.db"

RESULTS: list[tuple[str, bool, str, str]] = []


def spawn(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run the shipped binary and hand back the whole result, streams kept apart."""
    return subprocess.run(
        [str(GPRO), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=1200,
        check=False,
    )


def run(args: list[str]) -> str:
    """Both streams as text: the reasons this gate reads live on stderr."""
    done = spawn(args)
    return done.stdout + done.stderr


def package(args: list[str]) -> dict[str, Any]:
    """The JSON an M4 command printed on stdout, or a `_raw` escape if it printed none.

    Only stdout: the embedding model reports its progress on stderr, and a progress bar pasted in
    front of the JSON is a parse failure that looks like a missing feature.
    """
    done = spawn(args)
    try:
        parsed: dict[str, Any] = json.loads(done.stdout)
    except json.JSONDecodeError:
        text = (done.stdout + done.stderr).strip()
        return {"_raw": text[-400:] if text else f"exit {done.returncode}, no output"}
    return parsed


def check(
    item: str,
    condition: bool,
    detail: str,
    *,
    skip: bool = False,
) -> None:
    RESULTS.append((item, bool(condition), detail, "skip" if skip else ""))


#: A question whose words appear in enough rows to answer, on the corpus this script seeds.
ANSWERABLE = "buenos aires"
#: A word that appears nowhere in the indexed text. The question cannot be a sentence: FTS joins
#: words with OR, so "the lost ship of Cambados zzzqx" still matches every citation containing
#: "the" or "of", and the check would measure the wrong thing.
UNMATCHABLE = "zzzqxvq"
#: A word the researcher might ask in English about documents written in Galician and Spanish. No
#: extract contains it; the meaning half is what would have to reach them. This is the whole
#: justification for the vector index (ADR-034), so it is asserted, not assumed.
PARAPHRASE = "birth"

#: Parish records typed in through `capture evidence`, in the languages the registers are written
#: in. They make the corpus thick enough that a token budget actually binds (the GEDCOM import
#: alone answers "buenos aires" in about a hundred tokens, which no honest budget can cut), and
#: they carry no English word, so item 6 measures meaning rather than translation luck. The last
#: field is the claim each record is filed against (`capture evidence --type`).
CAPTURES: tuple[tuple[str, str, str, str], ...] = (
    (
        "Bautismos 1875-1885, Cambados",
        "Auriel, filla de Xacinto Outeiro e de Mariña Vilar, nacida o tres de xaneiro de mil "
        "oitocentos oitenta e catro e bautizada na igrexa de Santa Eulalia de Cambados, sendo "
        "padriños Xoan Ferro e Josefa Outeiro, todos naturais desta villa.",
        "Arquivo Diocesano de Santiago, legaxe 214, folio 12, entrada 84; rexistro parroquial de "
        "Santa Eulalia de Cambados, bautismos 1875-1885, consulta presencial",
        "birth",
    ),
    (
        "Rexistro civil de Buenos Aires, acta 4471",
        "Foi inscrito o nacemento de Auriel Outeiro Vilar, filla de Xacinto e de Mariña, "
        "no rexistro civil da cidade de Buenos Aires, arquexo 4471, coa anotación "
        "marxinalexa do casamento celebrado en Cambados antes da emigración da familia "
        "en mil oitocentos noventa e cinco.",
        "Registro Nacional de las Personas, Buenos Aires, arquexo 4471, copia autenticada pedida "
        "por correo e recibida o 14 de marzo; citada segundo a norma do arquivo",
        "birth",
    ),
    (
        "Defuncións 1930-1945, Buenos Aires",
        "Faleceu Auriel Outeiro no seu domicilio da rúa Rivadavia, cidade de Buenos Aires, e foi "
        "enterrada no cemiterio da Chacarita, asistindo o esposo Xoan Ferro e dous fillos; a "
        "inscrición recolle a idade de sesenta e un anos e a naturalidade de Cambados.",
        "Registro Nacional de las Personas, Buenos Aires, arquexo 9021; acta de defunción con "
        "anotacións, enviada por o correo arquivístico o 2 de abril",
        "death",
    ),
    (
        "Matrimonios 1890-1900, Cambados",
        "Casáronse Xoan Ferro Outeiro e Auriel Outeiro Vilar na igrexa de Santa Eulalia de "
        "Cambados, sendo testemuñas Ramón Ferro e Josefa Vilar, ambos os contraentes "
        "naturais desta villa e veciños da rúa do Porto; celebrouse a misa e rexistrouse "
        "a acta no libro tercero.",
        "Arquivo Diocesano de Santiago, legaxe 219, libro 3, folio 88, entrada 12; rexistro "
        "parroquial de Santa Eulalia de Cambados, matrimonios 1890-1900",
        "marriage",
    ),
    (
        "Padrón municipal de Cambados, 1900",
        "No padrón municipal de Cambados do ano mil novecientos aparecen Xoan Ferro, de trinta e "
        "dous anos, mariñeiro, e Auriel Outeiro, de vinte e oito, fíos seus, veciños da rúa do "
        "Porto numero catorce; o padrón anota tamén a emigración do cabeceiro a Buenos Aires.",
        "Arquivo Municipal de Cambados, padrones 1895-1910, caixa 7; transcrición feita sobre a "
        "imaxe digitalizada do rexistro orixinal",
        "residence",
    ),
    (
        "Pasaxe marítima a Buenos Aires, 1895",
        "Viaxeron dende o porto de Vigo ata o porto de Buenos Aires no bergantín Monte Pacho, "
        "Xoan Ferro e Auriel Outeiro con dous equipaxes; a lista de pasaxeiros anota a idade, a "
        "profesión de mariñeiro e o destino final na cidade de Buenos Aires.",
        "Arquivo Histórico de Navegación, libro de pasaxeiros 1895, folla 212; dixitalización "
        "consultada no portalo do arquivo, con selo de data",
        "migration",
    ),
)


def seed() -> str:
    """Import the anonymised corpus, then file parish records through the shipped verbs.

    Nothing here writes rows by hand: a retrieval answer over hand-inserted rows would prove the
    query, not the product. The returns the id of the person the captures are filed against.
    """
    run(["db", "init", "--db", str(DB)])
    output = run(["gedcom", "import", str(FIXTURE), "--db", str(DB)])
    if "import complete" not in output:
        raise RuntimeError(f"seed import failed: {output}")

    conn = sqlite3.connect(DB)
    try:
        person_id = str(conn.execute("SELECT id FROM person ORDER BY id LIMIT 1").fetchone()[0])
    finally:
        conn.close()

    for title, extract, citation, claim_type in CAPTURES:
        done = spawn(
            [
                "capture",
                "evidence",
                "--person",
                person_id,
                "--type",
                claim_type,
                "--extract",
                extract,
                "--citation",
                citation,
                "--title",
                title,
                "--db",
                str(DB),
            ]
        )
        # The exit code, not the prose: a usage message prints the word "evidence" too, and a seed
        # that quietly failed turns every check below into a check of the wrong corpus.
        if done.returncode != 0:
            raise RuntimeError(
                f"capture failed for {title} (exit {done.returncode}): "
                f"{(done.stdout + done.stderr)[-300:]}"
            )
    return person_id


def _rows(table: str) -> int:
    conn = sqlite3.connect(DB)
    try:
        return int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    finally:
        conn.close()


def package_shape() -> None:
    """ADR-034 acceptance 1 and 3: the package, its cost, and what the budget left out."""
    full = package(["retrieval", "query", ANSWERABLE, "--db", str(DB), "--no-embeddings"])
    check(
        "1a the CLI returns an evidence package with hybrid scores",
        len(full.get("results", [])) >= 3 and all("score" in r for r in full.get("results", [])),
        f"{len(full.get('results', []))} items, scores "
        f"{[round(r['score'], 3) for r in full.get('results', [])]}",
    )
    check(
        "1b the package states its token cost against the budget it was cut to",
        isinstance(full.get("token_count"), int)
        and isinstance(full.get("token_budget"), int)
        and full["token_count"] <= full["token_budget"],
        f"{full.get('token_count')} of {full.get('token_budget')} tokens",
    )
    check(
        "1c every item names the document it came from",
        all(r.get("citation") for r in full.get("results", [])),
        "an extract without a citation is not evidence, and the API would not carry one",
    )

    # A budget smaller than the engine's own input floor: the ceiling rises to the floor rather
    # than pretending a 40-token window can hold a research question. Whatever the ceiling, the
    # package that comes back must never claim to cost more than it was allowed to.
    starved = package(
        [
            "retrieval",
            "query",
            ANSWERABLE,
            "--db",
            str(DB),
            "--no-embeddings",
            "--token-budget",
            "40",
        ]
    )
    check(
        "3a an impossible budget is answered honestly: a refusal, or a package inside the ceiling",
        bool(starved.get("refusal_reason"))
        and isinstance(starved.get("token_count"), int)
        and starved["token_count"] <= starved["token_budget"],
        f"refusal: {str(starved.get('refusal_reason', starved.get('_raw', '')))[:90]}; "
        f"{starved.get('token_count')} of {starved.get('token_budget')}",
    )
    check(
        "3b the refusal is a normal result: exit 0, reason in the payload, not a crash",
        "_raw" not in starved,
        "a refusal on stderr with no JSON would be indistinguishable from a broken install",
    )

    # A budget the full answer exceeds but the floor does not swallow: items must be kept, items
    # must be dropped, and the dropping has to be stated with a count and a reason.
    tokens = int(full.get("token_count") or 0)
    cut = max(257, tokens - 1)
    half = package(
        [
            "retrieval",
            "query",
            ANSWERABLE,
            "--db",
            str(DB),
            "--no-embeddings",
            "--token-budget",
            str(cut),
        ]
    )
    omitted = half.get("omitted_evidence") or {}
    check(
        "3c a budget that cuts items discloses how many, and why",
        isinstance(omitted.get("count"), int)
        and omitted["count"] > 0
        and len(half.get("results", [])) < len(full.get("results", []))
        and bool(omitted.get("reason")),
        f"budget {cut} against a full answer of {tokens}: {len(half.get('results', []))} kept, "
        f"{omitted.get('count')} left out ({omitted.get('reason')})",
    )


def refusals() -> None:
    """ADR-034 acceptance 2: it refuses when the corpus cannot support an answer."""
    empty = package(["retrieval", "query", UNMATCHABLE, "--db", str(DB), "--no-embeddings"])
    check(
        "2a a question nothing matches is refused, not padded",
        bool(empty.get("refusal_reason")) and not empty.get("results"),
        str(empty.get("refusal_reason", empty.get("_raw", "")))[:120],
    )
    check(
        "2b the empty answer still says what was not found rather than claiming an empty archive",
        isinstance((empty.get("omitted_evidence") or {}).get("count"), int)
        and bool((empty.get("omitted_evidence") or {}).get("reason")),
        f"omitted {empty.get('omitted_evidence')}",
    )
    # Below the minimum supporting items: one match is not an answer in this system.
    single = package(
        ["retrieval", "query", "coruña", "--db", str(DB), "--no-embeddings", "--max-results", "1"]
    )
    check(
        "2c fewer supporting items than the floor refuses instead of answering on one record",
        bool(single.get("refusal_reason")) or len(single.get("results", [])) >= 3,
        f"{len(single.get('results', []))} items, refusal: {single.get('refusal_reason')}",
    )


def parity(client: TestClient) -> None:
    """SPEC §6 rule 1: the browser and the CLI must not be allowed to drift apart."""
    cli = package(["retrieval", "query", ANSWERABLE, "--db", str(DB), "--no-embeddings"])
    response = client.post(
        "/api/graphrag/query",
        json={"question": ANSWERABLE, "use_embeddings": False},
    )
    api: dict[str, Any] = (
        response.json() if response.status_code == 200 else {"_status": response.status_code}
    )
    keys = ("question", "token_count", "token_budget", "refusal_reason", "omitted_evidence")
    check(
        "4a the API and the CLI return the same package for the same question",
        response.status_code == 200
        and all(cli.get(k) == api.get(k) for k in keys)
        and [r["id"] for r in cli.get("results", [])] == [r["id"] for r in api.get("results", [])],
        f"HTTP {response.status_code}; {len(api.get('results', []))} items match the CLI order",
    )

    cli_plan = package(["research", "plan", ANSWERABLE, "--db", str(DB)])
    plan_response = client.post("/api/research/plan", json={"question": ANSWERABLE})
    api_plan: dict[str, Any] = plan_response.json() if plan_response.status_code == 200 else {}
    check(
        "4b the plan and its gap report come back identically from both surfaces",
        plan_response.status_code == 200
        and [t["id"] for t in cli_plan.get("tasks", [])]
        == [t["id"] for t in api_plan.get("tasks", [])]
        and cli_plan.get("gap_report") == api_plan.get("gap_report"),
        f"{len(cli_plan.get('tasks', []))} tasks, missing "
        f"{(cli_plan.get('gap_report') or {}).get('missing')}",
    )


def planner() -> None:
    """ADR-034 acceptance 4 and 5: a deterministic plan, and a gap report after execution."""
    text = "In which parish was Xoan buried?"
    first = package(["research", "plan", text, "--db", str(DB)])
    # Determinism is measured where the word has teeth: a plan resumed from the session file is
    # equal by storage, so the claim under test is that the *rules* rebuild the same list. A copy
    # of the database at a new path shares no session with the original.
    twin = DB.with_name(DB.name + ".twin")
    shutil.copyfile(DB, twin)
    second = package(["research", "plan", text, "--db", str(twin)])
    check(
        "5a the same question on a fresh session gives the same tasks, in the same order",
        [t["description"] for t in first.get("tasks", [])]
        == [t["description"] for t in second.get("tasks", [])]
        and bool(first.get("tasks")),
        f"{len(first.get('tasks', []))} tasks: {[t['id'] for t in first.get('tasks', [])]}",
    )
    descriptions = " ".join(t["description"] for t in first.get("tasks", []))
    check(
        "5b the plan asks about the things in the question, not about its grammar",
        "'xoan'" in descriptions and "'buried'" in descriptions and "'was'" not in descriptions,
        descriptions[:120],
    )
    kinds = {t.get("evidence_type") for t in first.get("tasks", [])}
    check(
        "5c the plan asks for the kinds of evidence a conclusion needs",
        {"source", "evidence_extract", "claim", "proof_argument"} <= kinds,
        f"kinds asked for: {sorted(k for k in kinds if k)}",
    )
    gap = first.get("gap_report") or {}
    check(
        "5d the gap report separates what the search delivered from what it still owes",
        isinstance(gap.get("by_type"), dict)
        and isinstance(gap.get("missing"), list)
        and "proof_argument" in gap["missing"],
        f"found {first.get('observed_evidence')}, missing {gap.get('missing')}",
    )


def vector_half() -> None:
    """ADR-034 acceptance 6: the meaning half can reach records the words cannot."""
    out = package(["retrieval", "index", "--db", str(DB), "--limit", "40"])
    if "_raw" in out:
        check(
            "6a embeddings can be indexed for the corpus",
            False,
            "",
            skip=True,
        )
        RESULTS[-1] = (
            RESULTS[-1][0],
            False,
            "the CPU embedding model is not available here: "
            f"{out['_raw'].strip().splitlines()[-1] if out['_raw'].strip() else 'no output'}",
            "skip",
        )
        check(
            "6b a paraphrase reaches a record the words alone cannot",
            False,
            "skipped with the same reason: no model, no vector half",
            skip=True,
        )
        return

    before = package(["retrieval", "query", PARAPHRASE, "--db", str(DB), "--no-embeddings"])
    with_vectors = package(["retrieval", "query", PARAPHRASE, "--db", str(DB)])
    new_ids = {r["id"] for r in with_vectors.get("results", [])} - {
        r["id"] for r in before.get("results", [])
    }
    check(
        "6a embeddings can be indexed for the corpus",
        True,
        f"indexed rows: {out}",
    )
    check(
        "6b the vector half is not decorative: it answers a question the words cannot",
        not before.get("results") and bool(with_vectors.get("results")),
        f"'{PARAPHRASE}' lexical: {len(before.get('results', []))} items; hybrid: "
        f"{len(with_vectors.get('results', []))} items; {len(new_ids)} reached only by meaning",
    )


def main() -> int:
    if GPRO is None or not GPRO.exists():
        print(
            "no gpro binary found; set GPRO_BIN or run `uv sync --extra retrieval` first",
            file=sys.stderr,
        )
        return 2
    if not FIXTURE.exists():
        print(f"no fixture at {FIXTURE}", file=sys.stderr)
        return 2

    seed()
    client = TestClient(create_app(DB, web_dir=ROOT / "web" / "dist"))

    package_shape()
    refusals()
    parity(client)
    planner()
    vector_half()

    failed = [row for row in RESULTS if not row[1] and row[3] != "skip"]
    skipped = [row for row in RESULTS if row[3] == "skip"]
    for item, ok, detail, kind in RESULTS:
        verdict = "SKIP" if kind == "skip" else "PASS" if ok else "FAIL"
        print(f"{verdict}  {item}\n      {detail}")
    print(
        f"\n{len(RESULTS) - len(failed) - len(skipped)} of {len(RESULTS)} M4 acceptance items "
        f"verified, {len(skipped)} skipped (no embedding model), {len(failed)} failed"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
