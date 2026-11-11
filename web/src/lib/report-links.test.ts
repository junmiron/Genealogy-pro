/** The report links are built in one place, so they can be pinned in one place (SPEC §11 web tier).

The URLs are the only thing the browser needs to print a page, and a wrong URL prints nothing —
silently. Pinning the shape here means the person page and the chain panel cannot drift to two
different report routes.
*/

import { describe, expect, it } from "vitest";

import { argumentUrl, reportUrl } from "./report-links";

describe("report links", () => {
  it("point at the two report routes the API serves", () => {
    expect(reportUrl("PER-1")).toBe("/api/persons/PER-1/report");
    expect(argumentUrl("CLM-2")).toBe("/api/claims/CLM-2/argument");
  });

  it("escape an id that is not one", () => {
    // A crafted id must not become a path traversal or a second URL segment.
    expect(reportUrl("PER-1/../../api/persons/PER-2")).toBe(
      "/api/persons/PER-1%2F..%2F..%2Fapi%2Fpersons%2FPER-2/report"
    );
  });
});
