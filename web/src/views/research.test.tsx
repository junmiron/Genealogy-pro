/** The research view's first paint, and the two things it must never hide (ADR-034).

The package and the plan sections are rendered from the server's own payload shapes, so these tests
feed them exactly what `/api/graphrag/query` and `/api/research/plan` send. The assertions are about
what a researcher can see without opening a terminal: that the budget cut something, and that a
refusal reads as a refusal rather than as an empty result set.
*/

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { GraphragPackage, ResearchPlan } from "../lib/api";
import { EvidencePackage, PlanSection, Research } from "./research";

/** Reduce SSR markup to the words a researcher reads.

React splits text around every interpolation with an empty comment, so `40 of 800 tokens used` is not
one contiguous string in the markup. The claims under test are claims about the sentence, so the
sentence is what gets compared. */
function visible(html: string): string {
  return html.replace(/<!--[^>]*-->/g, "").replace(/<[^>]+>/g, "");
}

const ANSWERED: GraphragPackage = {
  question: "baptism of Xoan",
  results: [
    {
      id: "EVI-1",
      kind: "evidence",
      title: "Bautismos 1850-1860",
      citation: "AHHP, leg. 12",
      text: "baptism of Xoan, son of Xoan and María",
      score: 0.39,
    },
  ],
  token_count: 40,
  token_budget: 800,
  omitted_evidence: { count: 3, reason: "token budget cut" },
  refusal_reason: null,
};

const REFUSED: GraphragPackage = {
  ...ANSWERED,
  results: [],
  token_count: 0,
  omitted_evidence: { count: 0, reason: null },
  refusal_reason: "only 1 supporting item found; 3 is the minimum this system will answer on",
};

const PLAN: ResearchPlan = {
  question: "baptism of Xoan",
  tasks: [
    {
      id: "task001",
      description: "Retrieve sources whose title or citation contains any keyword",
      evidence_type: "source",
      budget_hint: 512,
      priority: 10,
      status: "open",
    },
    {
      id: "task002",
      description: "Assemble a proof argument linking collected evidence to a conclusion",
      evidence_type: "proof_argument",
      budget_hint: 1024,
      priority: 50,
      status: "open",
    },
  ],
  observed_evidence: ["source"],
  gap_report: { by_type: { source: 1, proof_argument: 1 }, total: 2, missing: ["proof_argument"] },
};

describe("research view first paint", () => {
  const html = renderToString(<Research />);

  it("asks the question and offers both M4 surfaces", () => {
    expect(html).toContain("Pregunta de investigación");
    expect(html).toContain("Buscar en el archivo");
    expect(html).toContain("Planificar esta pregunta");
    // The configuration the engine will use is on screen, not implicit.
    expect(html).toContain("Presupuesto de tokens");
    expect(html).toContain("Buscar también por significado");
  });

  it("invents no evidence before the question is asked", () => {
    expect(html).not.toContain("elemento(s) de evidencia");
    expect(html).not.toContain("Dejado fuera por el presupuesto");
  });
});

describe("the evidence package", () => {
  const text = visible(renderToString(<EvidencePackage pkg={ANSWERED} />));

  it("states the cost of the answer beside the budget it was cut to", () => {
    expect(text).toContain("40 de 800 tokens usados");
  });

  it("discloses what the budget left out", () => {
    expect(text).toContain("Dejado fuera por el presupuesto: 3");
    expect(text).toContain("token budget cut");
    expect(text).toContain("no es todo el archivo");
  });

  it("shows the quotation with the record it came from", () => {
    expect(text).toContain("baptism of Xoan, son of Xoan and María");
    expect(text).toContain("AHHP, leg. 12");
  });
});

describe("a refusal is an answer, not an empty result", () => {
  const html = renderToString(<EvidencePackage pkg={REFUSED} />);
  const text = visible(html);

  it("says in plain language that it will not answer, and why", () => {
    expect(text).toContain("No responderá esta pregunta con este corpus");
    expect(text).toContain("3 is the minimum this system will answer on");
  });

  it("does not present a refusal as a normal zero-item result", () => {
    expect(text).not.toContain("0 elemento(s) de evidencia");
  });

  it("styles it as an answer rather than a fault", () => {
    // A red error stripe would teach a researcher to read honesty as a malfunction.
    expect(html).toContain("research-refusal");
    expect(html).not.toContain('class="error"');
  });
});

describe("the plan and its gaps", () => {
  const text = visible(renderToString(<PlanSection plan={PLAN} />));

  it("lists the tasks in the order the rules produced them", () => {
    expect(text).toContain("Retrieve sources whose title or citation");
    expect(text).toContain("Assemble a proof argument");
    expect(text.indexOf("Retrieve sources") < text.indexOf("Assemble a proof")).toBe(true);
  });

  it("separates what the corpus delivered from what it still owes", () => {
    expect(text).toContain("Encontrado en el corpus");
    expect(text).toContain("registro de fuente");
    expect(text).toContain("Todavía falta");
    expect(text).toContain("un argumento de prueba (su razonamiento, por escrito)");
  });

  it("says what the gap report is measured against", () => {
    expect(text).toContain("lo que devolvió una búsqueda para esta pregunta");
  });
});
