/** Component tests for the tree and the chronology (Task 1.13; SPEC §11).

Rendered with `react-dom/server`, the same way the queue card is tested: the promise here is about
what a reader sees — every drawn line carries a band and a witness count, gaps sit in their own
panel instead of blending into the tree, and no percentage anywhere. No browser, no new
dependency (SPEC §12).
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";

import { describe, expect, it } from "vitest";

import { Tree, Timeline } from "../lib/api";
import { TimelinePanel } from "./timeline-panel";
import { TreePanel } from "./tree-panel";

const TREE: Tree = {
  root_id: "PER-1",
  root_label: "Aurora Outeiro",
  generations: 5,
  band_floor: "HIGHLY_LIKELY",
  nodes: [
    { person_id: "PER-1", label: "Aurora Outeiro", generation: 0, relation: "self", birth_year: 1884, death_year: null, contested: true, caveat: "a third claim for the same parent slot" },
    { person_id: "PER-2", label: "Jacinto Outeiro", generation: 1, relation: "parent", birth_year: null, death_year: null, contested: false, caveat: "" },
    { person_id: "PER-3", label: "Xoan Outeiro", generation: 0, relation: "sibling", birth_year: null, death_year: null, contested: false, caveat: "" },
  ],
  links: [
    { child_id: "PER-1", parent_id: "PER-2", slot: "father", band: "HIGHLY_LIKELY", score: 88, evidence_count: 2, claim_ids: ["CLM-1"], conflict_reasons: [], dashed: false },
    { child_id: "PER-1", parent_id: "PER-4", slot: "mother", band: "PROVEN", score: 96, evidence_count: 1, claim_ids: ["CLM-2"], conflict_reasons: ["excess is a disagreement about who the mother is"], dashed: false },
  ],
  unproven: [
    { child_id: "PER-1", child_label: "Aurora Outeiro", parent_id: "PER-5", parent_label: "Unknown Woman", band: "PROBABLE", score: 51, reason_code: "below_floor", detail: "below the tree floor of highly_likely", evidence_count: 1, claim_ids: ["CLM-3"] },
    { child_id: "PER-1", child_label: "Aurora Outeiro", parent_id: "PER-6", parent_label: "Retired Anchor", band: null, score: null, reason_code: "retired_support", detail: "the claim cites a retired record", evidence_count: 0, claim_ids: ["CLM-4"] },
  ],
  truncated: false,
  omitted_nodes: 0,
  discovered_nodes: 3,
  retired_endpoints: ["PER-6"],
};

const TIMELINE: Timeline = {
  person_id: "PER-1",
  entries: [
    { claim_id: "CLM-1", event: "birth", as_written: "1884-01-03", anchor_year: 1884, value: null, status: "PROVEN", band: "PROVEN", score: 96, evidence_count: 1 },
    { claim_id: "CLM-2", event: "marriage", as_written: "circa 1901", anchor_year: 1901, value: null, status: "PROVEN", band: "PROBABLE", score: 74, evidence_count: 3 },
  ],
  undated: [
    { claim_id: "CLM-3", event: "residence", as_written: "", anchor_year: null, value: "living in Buenos Aires", status: "PROVEN", band: "PROBABLE", score: 61, evidence_count: 1 },
  ],
  rejected: [
    { claim_id: "CLM-4", event: "death", as_written: "1900-01-01", anchor_year: 1900, value: null, status: "REJECTED", band: "PROVEN", score: 99, evidence_count: 1 },
  ],
  witness_count: 4,
};

describe("the tree panel", () => {
  const html = renderToString(<LocaleProvider initialLocale="en"><TreePanel tree={TREE} onOpenChain={() => {}} /></LocaleProvider>);

  it("states the floor the lines were drawn at", () => {
    expect(html).toContain("lines drawn at: highly likely or better");
  });

  it("every drawn line shows its band and its witness count", () => {
    expect(html).toContain("highly likely, 2 documents behind it");
    expect(html).toContain("proven, 1 document behind it");
  });

  it("a contested line is marked on the node, not hidden in the edge list", () => {
    expect(html).toContain("contested parentage");
    expect(html).toContain("Competing parentage");
  });

  it("unsupported claims get their own heading instead of being dropped", () => {
    expect(html).toContain("Asserted but not supported by the evidence");
    expect(html).toContain("below the tree floor of highly_likely");
    expect(html).toContain("the claim cites a retired record");
    expect(html).toContain("never scored");
  });

  it("names a line that ends in a retired record", () => {
    expect(html).toContain("line(s) end in a retired record");
  });

  it("every line, drawn or not, is a door to its chain", () => {
    // Two drawn edges and two unsupported claims: four conclusions, four buttons. The panel never
    // decides a verdict here -- the click just asks the server for the chain (SPEC §14 acceptance 4).
    expect(html.match(/<button type="button"/g)).toHaveLength(4)
  });

  it("never prints a percentage", () => {
    expect(html).not.toContain("%");
  });
});

describe("the timeline panel", () => {
  const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

  it("shows the dated conclusions with their band and witnesses", () => {
    expect(html).toContain("1884-01-03 — proven, 1 document behind it");
    expect(html).toContain("circa 1901 — probable, 3 documents behind it");
  });

  it("names the undated claims beside the line rather than dropping them", () => {
    expect(html).toContain("no date on these");
    expect(html).toContain("living in Buenos Aires");
  });

  it("keeps rejected conclusions off the line and says so", () => {
    expect(html).toContain("decided against, not on the line");
    expect(html).toContain("1900-01-01");
  });

  it("counts distinct extracts, not claims, and says so in the plural only when plural", () => {
    expect(html).toContain("4 distinct extracts behind the chronology");
    expect(html).not.toContain("extract(s)");
  });
});
