/** Tests for the queue's formatting rules (Task 1.12).

These are the rules the interface promises the researcher: a reason is required before a decision,
and a model's reading confidence is never shown as if it were a proof score. Both are places a UI
can quietly lie, so they are tested as behaviour, not as styling.
*/

import { describe, expect, it } from "vitest";

import { confidenceLabel, corrections, eventLabel, hasReason, pageLabel } from "./queue-format";
import type { QueueEntry } from "./api";

function entry(overrides: Partial<QueueEntry["proposal"]> = {}): QueueEntry {
  return {
    proposal: {
      id: "PRS-1",
      source_id: "SRC-1",
      subject_person_id: "PER-1",
      claim_type: "birth",
      extracted_text: "nació el 3 de enero de 1884",
      model_id: "qwen2.5-7b",
      prompt_hash: "0".repeat(64),
      status: "pending",
      value: "3 January 1884",
      event_date: "1884-01-03",
      media_id: null,
      transcript_segment_ids: [],
      page_number: 21,
      confidence: 91,
      match_status: null,
      match_reason: null,
      decision_note: null,
      result_claim_id: null,
      created_at: "2026-10-31T09:00:00Z",
      decided_at: null,
      ...overrides,
    },
    person: { id: "PER-1", label: "Aurora Núñez", normalized_name: "nunez, aurora" },
    source: {
      id: "SRC-1",
      citation: "Acta de bautismo 3-1-1884, parroquia de Cambados",
      title: "Acta de bautismo",
      tier: "primary",
      record_date: "1884",
    },
  };
}

describe("a decision needs a reason", () => {
  it("accepts a real sentence", () => {
    expect(hasReason("compared with the scan by hand")).toBe(true);
  });

  it("refuses empty, whitespace and missing notes", () => {
    expect(hasReason("")).toBe(false);
    expect(hasReason("   \n\t  ")).toBe(false);
    expect(hasReason(undefined)).toBe(false);
  });

  it("treats punctuation-only as a reason, because the server does", () => {
    // The rule is "someone said why", not "the why is well-written". Refusing a short note here
    // would reject decisions the repository is willing to record.
    expect(hasReason("yes")).toBe(true);
  });
});

describe("confidence is described, not presented as proof", () => {
  it("never prints a percentage", () => {
    for (const confidence of [99, 87, 72, 40, 0]) {
      const label = confidenceLabel(confidence);
      expect(label).not.toContain("%");
    }
  });

  it("says the model is unsure when the model is unsure", () => {
    expect(confidenceLabel(40)).toContain("barely legible");
    expect(confidenceLabel(72)).toContain("unsure");
    expect(confidenceLabel(97)).toContain("very sure");
  });

  it("names the absence instead of inventing a number", () => {
    expect(confidenceLabel(null)).toBe("no confidence reported");
  });
});

describe("what the reviewer sees about the claim", () => {
  it("shows the extracted value and date", () => {
    expect(eventLabel(entry())).toBe("birth: 3 January 1884 (1884-01-03)");
  });

  it("shows what is missing as missing", () => {
    const bare = entry({ value: null, event_date: null });
    expect(eventLabel(bare)).toBe("birth: no value extracted (no date extracted)");
  });

  it("shows the page only when the model was shown one", () => {
    expect(pageLabel(entry())).toBe("page 21");
    expect(pageLabel(entry({ page_number: null }))).toBe("");
  });
});


describe("what the reviewer endorses", () => {
  it("sends nothing when the reviewer changed nothing", () => {
    expect(corrections(entry().proposal, "3 January 1884", "1884-01-03")).toBeUndefined();
  });

  it("sends only the field that changed", () => {
    expect(corrections(entry().proposal, "", "1884-01-05")).toEqual({ event_date: "1884-01-05" });
    expect(corrections(entry().proposal, "5 January 1884", "")).toEqual({ value: "5 January 1884" });
  });

  it("sends both when both changed", () => {
    expect(corrections(entry().proposal, "5 January 1884", "1884-01-05")).toEqual({
      value: "5 January 1884",
      event_date: "1884-01-05",
    });
  });

  it("treats surrounding spaces as no change", () => {
    expect(corrections(entry().proposal, "  3 January 1884  ", " 1884-01-03 ")).toBeUndefined();
  });

  it("does not invent a value where the model extracted none", () => {
    const bare = entry({ value: null, event_date: null }).proposal;
    expect(corrections(bare, "", "")).toBeUndefined();
    expect(corrections(bare, "Cambados", "")).toEqual({ value: "Cambados" });
  });
});
