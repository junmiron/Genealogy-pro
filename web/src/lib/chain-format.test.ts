/** The wording a chain gets on screen (Task 1.14; SPEC §1 story 5, §4, §5).

These are the sentences a researcher reads when they click a conclusion, so the tests pin the two
rules the panel must never break: a score is points against the pack's budget, never a percentage;
and a leg the chain does not have is named as a missing leg beside the verdict rather than folded
into it (ADR-020).
*/

import { describe, expect, it } from "vitest";

import type { Chain } from "../lib/api";
import {
  calculationLines,
  conditionLines,
  conflictLine,
  gapLines,
  mediaLine,
  trailLines,
  verdictLine,
  witnessLine,
} from "./chain-format";

const CHAIN: Chain = {
  claim_id: "CLM-01a1934d-ab34-7fab-a4f1-d3e3a9226308",
  claim_type: "parent_child",
  subject_person_id: "PER-01a1934d-ab34-7fab-a4f1-d3e3a9226308",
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
  media: [
    {
      media_id: "MED-1",
      role: "scan of the register page",
      locator: "scans/register-folio-12.png",
      mime_type: "image/png",
      sha256: "0000000000000000000000000000000000000000000000000000000000000000",
      captured_at: "2026-10-30T12:00:00+00:00",
      segments: [
        { segment_id: "TRS-1", text: "Aurora, fillo de Jacinto Outeiro", confidence: 97, model_id: "kraken-lite" },
        { segment_id: "TRS-2", text: "[illegible line]", confidence: 41, model_id: "kraken-lite" },
      ],
      evidence_ids: ["EVI-1"],
    },
  ],
  conflicts: [
    {
      contradiction_id: "CON-1",
      field_name: "birth_year",
      severity: "minor",
      explanation: "the register names no year; the civil index states 1884",
      sides: ["born 1884", "year not stated"],
      resolved: false,
      outcome: null,
    },
  ],
  calculation: [
    { component: "source_quality", value: 1.0, weight: 30 },
    { component: "consistency", value: 0.7, weight: 15 },
  ],
  trail: [
    { at: "2026-10-30T12:00:00+00:00", actor: "user", action: "created", reason: "fixture" },
    { at: "2026-10-30T12:00:01+00:00", actor: "user", action: "status_changed", reason: "every gate condition met" },
  ],
  gaps: [],
  integrity: [],
};

describe("the verdict line", () => {
  it("names the person, the verdict and the state of the audit trail", () => {
    expect(verdictLine(CHAIN)).toBe("Outeiro, Aurora: proven — audit trail intact");
  });

  it("says out loud when the trail is broken instead of showing a partial one as the whole story", () => {
    const broken = { ...CHAIN, integrity: ["entry 3: the entry does not link to the one before it"] };
    expect(verdictLine(broken)).toContain("audit trail BROKEN (1 link)");
    expect(verdictLine(broken)).toContain("proven");
  });

  it("falls back to the id when no name is known, rather than inventing one", () => {
    const nameless = { ...CHAIN, subject_label: null };
    expect(verdictLine(nameless)).toContain(CHAIN.subject_person_id);
  });
});

describe("the gate and the gaps", () => {
  it("states the conditions that failed, one per line", () => {
    const unproven = {
      ...CHAIN,
      verdict: "not proven",
      proven: false,
      failed_conditions: ["1 supporting source(s), needs at least 2"],
    };
    expect(conditionLines(unproven)).toEqual(["1 supporting source(s), needs at least 2"]);
  });

  it("says plainly when nothing is missing", () => {
    expect(conditionLines(CHAIN)).toEqual(["every SPEC §5 condition passes"]);
    expect(gapLines(CHAIN)).toEqual(["nothing missing: every leg of the chain is present"]);
  });

  it("names a missing leg beside the verdict rather than changing it", () => {
    const thin = { ...CHAIN, gaps: ["no scan, photograph or pdf attached to this conclusion"] };
    expect(gapLines(thin)).toEqual(["no scan, photograph or pdf attached to this conclusion"]);
    expect(thin.verdict).toBe("proven");
  });
});

describe("the witness line", () => {
  it("carries the quote, the citation, the repository and the record date", () => {
    const line = witnessLine(CHAIN.witnesses[0]);
    expect(line).toContain('"Aurora, fillo de Jacinto Outeiro"');
    expect(line).toContain("Parish register of Santiago, folio 12, entry 84");
    expect(line).toContain("held at Archivo Diocesano de Santiago");
    expect(line).toContain("record date 1884");
    expect(line).toContain("seen 2026-10-30");
    expect(line).toContain("descends from Parish register of Santiago");
    expect(line).not.toContain("SRC-1");
  });

  it("names an empty field instead of leaving it blank", () => {
    const line = witnessLine({ ...CHAIN.witnesses[0], repository_reference: null, record_date: null });
    expect(line).toContain("no repository named");
    expect(line).toContain("record date not stated");
  });

  it("says the confidence is not stated rather than printing an empty number", () => {
    expect(witnessLine({ ...CHAIN.witnesses[0], confidence: null })).toContain("no confidence stated");
  });
  it("a root original the read cannot name keeps its id", () => {
    // No title row exists for SRC-9, so printing a title would be inventing a value (SPEC §4).
    expect(
      witnessLine({ ...CHAIN.witnesses[0], root_original_ids: ["SRC-9"], root_original_labels: ["SRC-9"] })
    ).toContain("descends from SRC-9");
  });

});

describe("the media line", () => {
  it("shows each transcribed line with the confidence of that line alone", () => {
    const line = mediaLine(CHAIN.media[0]);
    expect(line).toContain('"Aurora, fillo de Jacinto Outeiro" (97)');
    expect(line).toContain('"[illegible line]" (41)');
    expect(line).toContain("sha256 000000000000");
  });

  it("says when the bytes have not been fetched and when nothing is transcribed", () => {
    const unfetched = { ...CHAIN.media[0], sha256: null, captured_at: null, segments: [] };
    const line = mediaLine(unfetched);
    expect(line).toContain("bytes not fetched yet");
    expect(line).toContain("capture date not recorded");
    expect(line).toContain("no transcription");
  });
});

describe("the conflicts, the arithmetic and the trail", () => {
  it("puts both sides of a disagreement on the line and says whether it is settled", () => {
    const line = conflictLine(CHAIN.conflicts[0]);
    expect(line).toContain("the register names no year; the civil index states 1884");
    expect(line).toContain("open");
    expect(line).toContain('"born 1884" vs "year not stated"');
  });

  it("prints points against the budget, never a percentage", () => {
    const lines = calculationLines(CHAIN);
    expect(lines[0]).toBe("total 96 of 100 points (pack v1)");
    expect(lines[1]).toBe("source quality: 30 of 30 points");
    expect(lines[2]).toBe("consistency: 11 of 15 points");
    expect(lines.join(" ").includes("%")).toBe(false);
  });

  it("says the total has no parts when no calculation was stored", () => {
    expect(calculationLines({ ...CHAIN, calculation: [], score: null })).toEqual([
      "no calculation stored, so the total has no parts",
    ]);
  });

  it("lists the reasoning path oldest first, and says when there is none", () => {
    const lines = trailLines(CHAIN);
    expect(lines[0]).toContain("created by user: fixture");
    expect(lines[1]).toContain("status_changed by user: every gate condition met");
    expect(trailLines({ ...CHAIN, trail: [] })).toEqual(["no audit entries recorded for this conclusion"]);
  });

  it("prints no percentage in any chain sentence", () => {
    const all = [
      verdictLine(CHAIN),
      ...conditionLines(CHAIN),
      ...gapLines(CHAIN),
      ...CHAIN.witnesses.map(witnessLine),
      ...CHAIN.media.map(mediaLine),
      ...CHAIN.conflicts.map(conflictLine),
      ...calculationLines(CHAIN),
      ...trailLines(CHAIN),
    ];
    expect(all.some((line) => line.includes("%"))).toBe(false);
  });
});
