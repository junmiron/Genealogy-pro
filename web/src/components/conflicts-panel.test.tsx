/** The panel shows both sides and never decides anything (Task 1.15; SPEC §6 rule 1, §14 acceptance 5).

Rendered with `react-dom/server` like the other panels: no browser, no new dependency. The promise is
narrow — an open conflict and a settled one both appear, the sweep button is a plain button whose
handler is passed in from the page (the decision belongs to the server), and no percentage or raw
severity number leaks into the markup.
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";

import { describe, expect, it } from "vitest";

import type { Conflict, SweepReport } from "../lib/api";
import { ConflictsPanel } from "./conflicts-panel";

const OPEN: Conflict = {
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

const SETTLED: Conflict = {
  ...OPEN,
  id: "CON-2",
  subject_label: "Ramón Outeiro",
  field_name: "birth_date",
  severity: "minor",
  explanation: "old-style and new-style calendar for the same entry",
  resolved: true,
  outcome: "reconciled",
  outcome_label: "reconciled: both sides turned out true",
  preferred_side: null,
};

function render(conflicts: Conflict[], report: SweepReport | null = null) {
  return renderToString(
    <LocaleProvider initialLocale="en">
      <ConflictsPanel conflicts={conflicts} report={report} onScan={() => {}} />
    </LocaleProvider>
  );
}

describe("the panel", () => {
  it("shows both sides of an open disagreement", () => {
    const html = render([OPEN]);
    expect(html).toContain("who the mother is");
    expect(html).toContain("Rosa Seoane");
    expect(html).toContain("Carmen Outeiro");
    expect(html).toContain("cited by no extract");
    expect(html).toContain("still blocking proof");
  });

  it("keeps a settled disagreement on the page under its own heading", () => {
    const html = render([OPEN, SETTLED]);
    expect(html).toContain("Already settled");
    expect(html).toContain("Ramón Outeiro");
    expect(html).toContain("reconciled: both sides turned out true");
  });

  it("does not hide a settled conflict from the open list by forgetting it exists", () => {
    const html = render([SETTLED]);
    expect(html).toContain("Already settled");
    expect(html).not.toContain("still blocking proof");
  });

  it("says plainly when nothing is filed", () => {
    expect(render([])).toContain("No disagreement is filed for this person");
  });

  it("reports a sweep only after one was run", () => {
    expect(render([OPEN])).not.toContain("conflicts-sweep");
    const html = render(
      [OPEN],
      {
        claims_swept: 4,
        statements: 6,
        conflicts_found: 1,
        filed: 0,
        already_on_file: 1,
        notes: [],
      }
    );
    expect(html).toContain("swept 4 live conclusions, 1 disagreement found, 0 filed, 1 already on file");
  });

  it("offers the sweep as a button the page hands to the server, never as a local comparison", () => {
    const html = render([]);
    expect(html).toContain('<button type="button">Sweep this person&#x27;s records</button>');
  });

  it("prints no percentage anywhere", () => {
    expect(render([OPEN, SETTLED])).not.toContain("%");
  });
});
