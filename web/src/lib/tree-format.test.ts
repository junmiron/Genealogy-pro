/** The words a tree line is allowed to use (Task 1.13; SPEC §4).

SPEC §4 forbids two things a display layer can easily do by accident: presenting a band as a
percentage of truth, and dropping a claim the evidence does not support. These tests read the
rendered strings, because a string is what the reader actually sees.
*/

import { describe, expect, it } from "vitest";

import { Tree } from "../lib/api";
import {
  bandWords,
  contestedLines,
  eventWords,
  edgeLabel,
  gapLabel,
  identityLine,
  labelsOf,
  timelineLabel,
  truncationNote,
  witnessWords,
} from "./tree-format";

const NODES = [
  { person_id: "PER-1", label: "Aurora Outeiro", generation: 0, relation: "self", birth_year: 1884, death_year: null, contested: false, caveat: "" },
  { person_id: "PER-2", label: "Jacinto Outeiro", generation: 1, relation: "parent", birth_year: null, death_year: null, contested: false, caveat: "" },
  { person_id: "PER-3", label: "Unknown Woman", generation: 1, relation: "parent", birth_year: null, death_year: null, contested: true, caveat: "a third claim for the same slot" },
];

function tree(overrides: Partial<Tree> = {}): Tree {
  return {
    root_id: "PER-1",
    root_label: "Aurora Outeiro",
    generations: 5,
    band_floor: "HIGHLY_LIKELY",
    nodes: NODES,
    links: [
      {
        child_id: "PER-1",
        parent_id: "PER-2",
        slot: "father",
        band: "HIGHLY_LIKELY",
        score: 88,
        evidence_count: 2,
        claim_ids: ["CLM-1", "CLM-2"],
        conflict_reasons: [],
        dashed: false,
      },
    ],
    unproven: [
      {
        child_id: "PER-1",
        child_label: "Aurora Outeiro",
        parent_id: "PER-3",
        parent_label: "Unknown Woman",
        band: "PROBABLE",
        score: 51,
        reason_code: "below_floor",
        detail: "below the tree floor of highly_likely",
        evidence_count: 1,
        claim_ids: ["CLM-3"],
      },
    ],
    truncated: false,
    omitted_nodes: 0,
    discovered_nodes: 3,
    retired_endpoints: [],
    ...overrides,
  };
}

describe("bands and witnesses", () => {
  it("names a band in words and never as a percentage", () => {
    expect(bandWords("HIGHLY_LIKELY")).toBe("highly likely");
    expect(bandWords("PROVEN")).toBe("proven");
    expect(bandWords(null)).toBe("no band yet");
    for (const band of ["PROVEN", "HIGHLY_LIKELY", "PROBABLE", "POSSIBLE", "UNKNOWN", null]) {
      expect(bandWords(band)).not.toContain("%");
    }
  });

  it("counts documents, not claims", () => {
    expect(witnessWords(0)).toBe("no document behind it yet");
    expect(witnessWords(1)).toBe("1 document behind it");
    expect(witnessWords(4)).toBe("4 documents behind it");
  });

  it("a drawn line says both how firm it is and how many witnesses stand behind it", () => {
    const label = edgeLabel(tree().links[0], labelsOf(NODES));
    expect(label).toContain("Aurora Outeiro ← Jacinto Outeiro");
    expect(label).toContain("highly likely");
    expect(label).toContain("2 documents");
  });

  it("a dashed line is labelled as dashed, so it cannot be read as a drawn one", () => {
    const link = { ...tree().links[0], dashed: true };
    expect(edgeLabel(link, labelsOf(NODES))).toContain("dashed");
  });
});

describe("the gaps", () => {
  it("a gap states the claim, the reason and the scoring", () => {
    const label = gapLabel(tree().unproven[0]);
    expect(label).toContain("Aurora Outeiro ← Unknown Woman");
    expect(label).toContain("below the tree floor");
    expect(label).toContain("scored 51");
  });

  it("a claim nobody ever scored is called never scored, not zero", () => {
    const gap = { ...tree().unproven[0], score: null, band: null };
    expect(gapLabel(gap)).toContain("never scored");
  });

  it("competing parentage is visible rather than resolved in the browser", () => {
    const withRival = tree({
      links: [
        ...tree().links,
        {
          child_id: "PER-1",
          parent_id: "PER-3",
          slot: "mother",
          band: "PROVEN",
          score: 96,
          evidence_count: 1,
          claim_ids: ["CLM-4"],
          conflict_reasons: ["excess is a disagreement about who the mother is"],
          dashed: false,
        },
      ],
    });

    const lines = contestedLines(withRival, labelsOf(withRival.nodes));
    expect(lines).toHaveLength(1);
    expect(lines[0]).toBe(
      "Aurora Outeiro: Unknown Woman — excess is a disagreement about who the mother is"
    );
    expect(lines[0]).not.toContain("PER-1");
  });

  const MARIA = "PER-01a1934d-ab6c-7bb1-8fe2-950433428292";
  const ROSA = "PER-01a1934d-ab8e-7d5b-b76a-e59952aeb05c";
  const AURORA = "PER-01a1934d-ab34-7fab-a4f1-d3e3a9226308";

  const motherContest = (reason: string): Tree =>
    tree({
      nodes: [
        { person_id: AURORA, label: "Aurora Outeiro", generation: 0, relation: "self", birth_year: 1884, death_year: null, contested: true, caveat: "" },
        { person_id: MARIA, label: "Maria Seoane", generation: 1, relation: "parent", birth_year: null, death_year: null, contested: true, caveat: "" },
        { person_id: ROSA, label: "Rosa Seoane", generation: 1, relation: "parent", birth_year: null, death_year: null, contested: true, caveat: "" },
      ],
      links: [
        {
          child_id: AURORA,
          parent_id: MARIA,
          slot: "mother",
          band: "PROVEN",
          score: 96,
          evidence_count: 1,
          claim_ids: ["CLM-4"],
          conflict_reasons: [reason],
          dashed: false,
        },
      ],
    });

  it("a caveat naming a person by id is read as the name the tree already has", () => {
    const page = motherContest(`2 candidates occupy the mother position; this one and ${ROSA} disagree`);
    const line = contestedLines(page, labelsOf(page.nodes))[0];
    expect(line).toBe(
      `Aurora Outeiro: Maria Seoane — 2 candidates occupy the mother position; this one and Rosa Seoane disagree`
    );
    expect(line).not.toContain("PER-");
  });

  it("a person the tree never drew keeps the id it has rather than an invented name", () => {
    const page = motherContest("PER-01a1934d-ab99-7cc1-9de2-f0a1b2c3d4e5 is asserted here too");
    expect(contestedLines(page, labelsOf(page.nodes))[0]).toContain("PER-01a1934d-ab99");
  });
});

describe("the truncation", () => {
  it("reports how much of the walk was left out", () => {
    const big = tree({ truncated: true, omitted_nodes: 105, discovered_nodes: 605, nodes: NODES });
    expect(truncationNote(big)).toBe("truncated: 605 people reached, 3 drawn; 105 not shown");
  });

  it("a timeline line carries its band and its witness count", () => {
    const label = timelineLabel({
      event: "birth",
      as_written: "circa 1882",
      value: null,
      anchor_year: 1882,
      band: "PROBABLE",
      evidence_count: 3,
    });
    expect(label).toBe("circa 1882 — probable, 3 documents behind it");
    expect(label).not.toContain("%");
  });

  it("an undated conclusion shows what it says instead of a blank", () => {
    const label = timelineLabel({
      event: "residence",
      as_written: "",
      value: "living in Buenos Aires",
      anchor_year: null,
      band: null,
      evidence_count: 1,
    });
    expect(label).toBe("living in Buenos Aires — no band yet, 1 document behind it, no year to anchor to");
  });

  it("a date that cannot be anchored is labelled as unanchored, not as a year", () => {
    const label = timelineLabel({
      event: "residence",
      as_written: "some time before the war",
      value: null,
      anchor_year: null,
      band: "POSSIBLE",
      evidence_count: 1,
    });
    expect(label).toBe("some time before the war — possible, 1 document behind it, no year to anchor to");
  });

  it("a claim type is read as a word, not as the column it lives in", () => {
    expect(eventWords("parent_child")).toBe("parentage");
    expect(eventWords("identity_match")).toBe("identity match");
    // An unknown type is echoed rather than guessed at: inventing a word for it would be a claim.
    expect(eventWords("something_new")).toBe("something_new");
    const label = timelineLabel({
      event: "parent_child",
      as_written: "",
      value: null,
      anchor_year: null,
      band: "PROVEN",
      evidence_count: 2,
    });
    expect(label).toBe("parentage — proven, 2 documents behind it, no year to anchor to");
  });

  it("an identity names the years it has and calls the missing ones missing", () => {
    expect(identityLine({ birth_year: 1884, death_year: 1960, sex: "F" })).toBe(
      "born 1884, died 1960, sex: F"
    );
    // A blank would be read as "no record gives a year", which is a stronger claim than the data.
    expect(identityLine({ birth_year: null, death_year: null, sex: null })).toBe(
      "no birth or death year on any record yet"
    );
    expect(identityLine({ birth_year: 1884, death_year: null, sex: null })).toBe(
      "born 1884, death year unknown, sex not recorded"
    );
  });
});