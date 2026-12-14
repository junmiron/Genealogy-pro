/** The decision guard, tested without a browser (Task 1.12; SPEC §11 wants component-level tests).

The two rules here are the ones the whole review queue exists for: a decision without a reason does
not exist, and a rejection cannot smuggle in an endorsement. Both were previously written inline in
the component, where they could only be checked by clicking.
*/

import { describe, expect, it } from "vitest";

import type { Proposal } from "./api";
import { decisionFor, endorsementOf } from "./decisions";

function proposal(partial: Partial<Proposal> = {}): Proposal {
  return {
    id: "PRS-1",
    source_id: "SRC-1",
    media_id: null,
    transcript_segment_ids: [],
    page_number: 21,
    claim_type: "birth",
    subject_person_id: "PER-1",
    value: "3 January 1884",
    event_date: "1884-01-03",
    extracted_text: "nació el 3 de enero de 1884",
    confidence: 93,
    match_status: null,
    match_reason: null,
    model_id: "qwen2.5-7b-instruct",
    prompt_hash: "a".repeat(64),
    status: "pending",
    decided_at: null,
    decision_note: null,
    result_claim_id: null,
    created_at: "2026-10-31T09:00:00Z",
    ...partial,
  };
}

describe("a card opens with what the model read", () => {
  it("fills the endorsement fields from the extraction", () => {
    expect(endorsementOf(proposal())).toEqual({ value: "3 January 1884", eventDate: "1884-01-03" });
  });

  it("leaves blank what the model did not extract", () => {
    const bare = proposal({ value: null, event_date: null });
    expect(endorsementOf(bare)).toEqual({ value: "", eventDate: "" });
  });
});

describe("decisions the queue is allowed to send", () => {
  it("refuses a decision with no reason", () => {
    expect(decisionFor("accepted", proposal(), "", endorsementOf(proposal()))).toBeNull();
    expect(decisionFor("rejected", proposal(), "   ", endorsementOf(proposal()))).toBeNull();
  });

  it("accepts as read when nothing was edited", () => {
    const draft = endorsementOf(proposal());
    expect(decisionFor("accepted", proposal(), "checked the scan", draft)).toEqual({
      note: "checked the scan",
      correction: undefined,
    });
  });

  it("carries a correction when the reviewer changed the date", () => {
    const decision = decisionFor("accepted", proposal(), "the day is the 5th", {
      value: "3 January 1884",
      eventDate: "1884-01-05",
    });
    expect(decision).toEqual({ note: "the day is the 5th", correction: { event_date: "1884-01-05" } });
  });

  it("sends no correction with a rejection, however much the reviewer typed", () => {
    const decision = decisionFor("rejected", proposal(), "wrong person entirely", {
      value: "someone else",
      eventDate: "1900-01-01",
    });
    expect(decision).toEqual({ note: "wrong person entirely", correction: undefined });
  });

  it("trims the reason it records", () => {
    const decision = decisionFor("rejected", proposal(), "  the index names a different child  ", {
      value: "",
      eventDate: "",
    });
    expect(decision?.note).toBe("the index names a different child");
  });
});
