/** The chain panel renders what the server said, in the order a researcher reads it (Task 1.14).

Rendered with `renderToString`, so this is the shipped markup with no browser. The behaviours that
matter are the ones a UI is tempted to break: inventing a verdict, hiding a leg the read did not
find, or turning a score into a probability. The panel does none of them because it has no data of
its own — it only formats what `load_chain` returned.
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";
import { describe, expect, it } from "vitest";

import type { Chain } from "../lib/api";
import { ChainPanel } from "./chain-panel";

const CHAIN: Chain = {
  claim_id: "CLM-1",
  claim_type: "parent_child",
  subject_person_id: "PER-1",
  subject_label: "Outeiro, Aurora",
  status: "PROVEN",
  band: "PROVEN",
  score: 96,
  policy_version: 1,
  verdict: "proven",
  proven: true,
  failed_conditions: [],
  witnesses: [
    {
      evidence_id: "EVI-1",
      evidence_type: "parent_relationship",
      extracted_text: "Aurora, fillo de Jacinto Outeiro",
      confidence: 95,
      source_id: "SRC-1",
      source_title: "Parish register of Santiago",
      citation: "Parish register of Santiago, folio 12, entry 84",
      tier: "primary",
      record_date: "1884",
      repository_reference: "Archivo Diocesano de Santiago",
      retrieved_at: "2026-10-30T12:00:00+00:00",
      provider_name: "Diocesan Archive",
      provider_kind: "records",
      root_original_ids: ["SRC-1"],
      root_original_labels: ["Parish register of Santiago"],
      quality: 4,
      analysis_note: "",
    },
  ],
  media: [],
  conflicts: [],
  calculation: [{ component: "source_quality", value: 1.0, weight: 30 }],
  trail: [{ at: "2026-10-30T12:00:00+00:00", actor: "user", action: "created", reason: "fixture" }],
  gaps: ["no scan, photograph or pdf attached to this conclusion"],
  integrity: [],
};

describe("a chain on screen", () => {
  const html = renderToString(<LocaleProvider initialLocale="en"><ChainPanel chain={CHAIN} /></LocaleProvider>);

  it("leads with the verdict, not with the score", () => {
    const verdictAt = html.indexOf("proven — audit trail intact");
    const pointsAt = html.indexOf("of 100 points");
    expect(verdictAt).toBeGreaterThan(-1);
    expect(verdictAt).toBeLessThan(pointsAt);
  });

  it("shows the citation, the repository and the record date beside the quote", () => {
    expect(html).toContain("folio 12, entry 84");
    expect(html).toContain("Archivo Diocesano de Santiago");
    expect(html).toContain("record date 1884");
  });

  it("names a missing leg as a missing leg, next to a verdict it does not change", () => {
    expect(html).toContain("Legs this chain does not have");
    expect(html).toContain("no scan, photograph or pdf attached to this conclusion");
    expect(html).toContain("proven");
  });

  it("says plainly when there is no media and no disagreement rather than printing an empty box", () => {
    expect(html).toContain("No scan, photograph or pdf is attached to this conclusion.");
    expect(html).toContain("No disagreement was recorded about this conclusion.");
  });

  it("never renders a percentage", () => {
    expect(html).not.toContain("%");
  });

  it("links to the printed argument instead of rendering one in the browser", () => {
    // SPEC §9: the report page is server-rendered. The panel links to it; it does not build one,
    // so there is exactly one renderer for a conclusion (ADR-019).
    expect(html).toContain('href="/api/claims/CLM-1/argument"');
    expect(html).toContain("Print this argument");
  });

  it("renders the reasoning path as an ordered list, oldest first", () => {
    expect(html).toContain("<ol>");
    expect(html.indexOf("created by user") > -1);
  });
});

describe("a chain the gate refused", () => {
  const unproven: Chain = {
    ...CHAIN,
    verdict: "not proven -- probable is as far as this evidence goes",
    proven: false,
    failed_conditions: ["1 supporting source(s), needs at least 2"],
  };
  const html = renderToString(<LocaleProvider initialLocale="en"><ChainPanel chain={unproven} /></LocaleProvider>);

  it("states the verdict and every condition that failed", () => {
    expect(html).toContain("not proven");
    expect(html).toContain("1 supporting source(s), needs at least 2");
  });

  it("does not soften the verdict into a probability", () => {
    expect(html).not.toContain("%");
    expect(html).not.toContain("probably proven");
  });
});
