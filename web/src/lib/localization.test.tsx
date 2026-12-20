/** Legacy panels and their format helpers speak both catalog languages. */

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { CoveragePanel } from "../components/coverage-panel";
import { LocaleProvider } from "./i18n";
import { serverLine, modelLine, offLine } from "./ai-status";
import { conflictLine, sideLine } from "./conflict-format";
import { gapLine } from "./coverage-format";
import { livingWords } from "./living-wording";
import { confidenceLabel } from "./queue-format";
import { bandWords, edgeLabel, identityLine, timelineLabel } from "./tree-format";

describe("legacy format helpers follow the locale", () => {
  it("translates tree bands, witnesses and identity wording", () => {
    expect(bandWords("PROVEN", "es")).toBe("probado");
    expect(identityLine({ birth_year: 1884, death_year: 1960, sex: "F" }, "es")).toContain(
      "nacimiento: 1884"
    );
    expect(
      timelineLabel(
        {
          event: "birth",
          as_written: "circa 1882",
          value: null,
          anchor_year: 1882,
          band: "PROBABLE",
          evidence_count: 3,
        },
        "es"
      )
    ).toContain("3 documentos lo respaldan");
    expect(
      edgeLabel(
        {
          child_id: "PER-1",
          parent_id: "PER-2",
          slot: "father",
          band: "HIGHLY_LIKELY",
          score: 88,
          evidence_count: 2,
          claim_ids: ["CLM-1"],
          conflict_reasons: [],
          dashed: false,
        },
        { "PER-1": "Aurora", "PER-2": "Jacinto" },
        "es"
      )
    ).toContain("muy probable, 2 documentos lo respaldan");
  });

  it("translates coverage, conflicts, living wording, queue confidence and AI status", () => {
    expect(gapLine({ person_id: "PER-1", label: "Aurora", gaps: [], advice: [] }, "es")).toBe(
      "Aurora — sin vacíos"
    );
    expect(
      conflictLine(
        {
          id: "CON-1",
          subject_label: "Aurora",
          field_name: "mother",
          severity: "major",
          explanation: "dos registros",
          sides: [],
          resolved: false,
          outcome: null,
          outcome_label: null,
          preferred_side: null,
        },
        "es"
      )
    ).toContain("quién es la madre — mayor");
    expect(
      sideLine(
        { side: 1, assertion: "Rosa", claim_id: "C", evidence_id: null, owner: "conclusion", sources: [] },
        "es"
      )
    ).toContain("sin cita de ningún extracto");
    expect(
      livingWords({ status: "living", source: "the heuristic", reason: "sin defunción" }, "es")
    ).toContain("Marcada como viva");
    expect(confidenceLabel(91, "es")).toContain("bastante seguro");
    const status = {
      backend: "strata",
      base_url: "http://127.0.0.1:8080",
      available: true,
      reason: null,
      guidance: null,
      note: null,
      models: [
        { model_id: "m", loaded: true, context_length: 4096, vision: true, embeddings: false },
      ],
      off: [],
      cached: false,
    };
    expect(serverLine(status, "es")).toContain("accesible");
    expect(modelLine(status.models[0], "es")).toContain("cargado");
    expect(offLine(status, "es")).toContain("Nada asistido por IA está desactivado");
  });

  it("renders the coverage panel chrome in Spanish while keeping the server headline", () => {
    const html = renderToString(
      <LocaleProvider initialLocale="es">
        <CoveragePanel coverage={null} />
      </LocaleProvider>
    );
    expect(html).toContain("Cobertura de fuentes");
    expect(html).toContain("Nada cargado aún");
  });
});
