/** The wording of a filed disagreement (Task 1.15; SPEC §10, §14 acceptance 5).

Two things these tests pin down: both sides always appear, and nowhere does a severity turn into a
number or a percentage. Severity is the word `classify_severity` produced on the server; the browser
only prints it.
*/

import { describe, expect, it } from "vitest";

import type { Conflict } from "../lib/api";
import { conflictLine, fieldWord, outcomeLine, sideLine, sweepLine } from "./conflict-format";

const CONFLICT: Conflict = {
  id: "CON-1",
  subject_label: "Aurora Outeiro",
  field_name: "mother",
  severity: "major",
  explanation: "two records name different mothers for the same child",
  sides: [
    {
      side: 1,
      assertion: "Rosa Seoane",
      claim_id: "CLM-1",
      evidence_id: "EVI-1",
      owner: "conclusion",
      sources: ["baptism entry, 12 March 1884"],
    },
    {
      side: 2,
      assertion: "Carmen Outeiro",
      claim_id: "CLM-2",
      evidence_id: null,
      owner: "conclusion",
      sources: [],
    },
  ],
  resolved: false,
  outcome: null,
  outcome_label: null,
  preferred_side: null,
};

describe("field words", () => {
  it("turns a stored field into what a genealogist would say", () => {
    expect(fieldWord("mother")).toBe("who the mother is");
    expect(fieldWord("birth_date")).toBe("birth date");
    expect(fieldWord("parent_position")).toBe("who holds a parent position");
  });

  it("leaves an unknown field name alone rather than guessing", () => {
    expect(fieldWord("marriage")).toBe("marriage");
  });
});

describe("sides", () => {
  it("names the side and the documents behind it", () => {
    expect(sideLine(CONFLICT.sides[0])).toBe(
      "Rosa Seoane — a conclusion, from baptism entry, 12 March 1884"
    );
  });

  it("says out loud when a side cites nothing", () => {
    expect(sideLine(CONFLICT.sides[1])).toBe("Carmen Outeiro — a conclusion, cited by no extract");
  });
});

describe("the whole conflict", () => {
  it("states subject, field, severity and the reason in one line", () => {
    expect(conflictLine(CONFLICT)).toBe(
      "Aurora Outeiro: who the mother is — major. two records name different mothers for the same child"
    );
  });

  it("carries no percentage and no number standing in for severity", () => {
    const line = conflictLine(CONFLICT) + outcomeLine(CONFLICT);
    expect(line).not.toMatch(/\d+/);
    expect(line).not.toContain("%");
  });

  it("says an open conflict still blocks proof", () => {
    expect(outcomeLine(CONFLICT)).toBe("still blocking proof");
  });

  it("says how a settled one was settled, using the server's own words", () => {
    expect(
      outcomeLine({
        ...CONFLICT,
        resolved: true,
        outcome: "reconciled",
        outcome_label: "reconciled: both sides turned out true",
        preferred_side: null,
      })
    ).toBe("reconciled: both sides turned out true");
    expect(
      outcomeLine({
        ...CONFLICT,
        resolved: true,
        outcome: "resolved_in_favour",
        outcome_label: "decided in favour of one side",
        preferred_side: 1,
      })
    ).toBe("decided in favour of one side; side 1 was preferred");
  });

  it("does not re-spell an outcome the server already worded", () => {
    // The vocabulary lives in `app/conflict_view.py`; a browser-side table would drift from it.
    expect(
      outcomeLine({
        ...CONFLICT,
        resolved: true,
        outcome: "resolved_in_favour",
        outcome_label: "the parish register was read later",
        preferred_side: null,
      })
    ).toBe("the parish register was read later");
  });
});

describe("what a sweep reports", () => {
  it("counts swept conclusions, found conflicts and newly filed ones", () => {
    expect(
      sweepLine({
        claims_swept: 3,
        statements: 5,
        conflicts_found: 2,
        filed: 2,
        already_on_file: 0,
        notes: [],
      })
    ).toBe("swept 3 live conclusions, 2 disagreements found, 2 filed");
  });

  it("says when nothing was new, so a second sweep is not read as a failure", () => {
    expect(
      sweepLine({
        claims_swept: 1,
        statements: 2,
        conflicts_found: 1,
        filed: 0,
        already_on_file: 1,
        notes: [],
      })
    ).toBe("swept 1 live conclusion, 1 disagreement found, 0 filed, 1 already on file");
  });

  it("keeps the notes a sweep produced visible", () => {
    const line = sweepLine({
      claims_swept: 2,
      statements: 3,
      conflicts_found: 0,
      filed: 0,
      already_on_file: 0,
      notes: ["one retired place skipped"],
    });
    expect(line).toContain("(one retired place skipped)");
  });
});
