/** The living verdict, in words the screen can show (Task 2.1; AD-13, SPEC §11).

The browser never decides whether someone is living; it repeats what the server said. These tests
pin the two things that must never happen in that repetition: the reason is always present, and no
percentage ever appears.
*/

import { describe, expect, it } from "vitest";

import { livingWords, redactionNote } from "./living-wording";

const LIVING = { status: "living", source: "the heuristic", reason: "no death record, born 1958" };
const DECIDED = { status: "not living", source: "the record", reason: "a death record names 1940" };
const UNKNOWN = { status: "undecidable", source: "the heuristic", reason: "no birth year, no death record" };

describe("living wording", () => {
  it("names the verdict and who made it", () => {
    expect(livingWords(LIVING)).toBe("Flagged living — the rule inferred: no death record, born 1958");
    expect(livingWords(DECIDED)).toBe("Not living — a person decided: a death record names 1940");
  });

  it("says undecidable instead of guessing", () => {
    const line = livingWords(UNKNOWN);
    expect(line).toContain("undecidable");
    expect(line).not.toContain("living —");
  });

  it("never prints a percentage (SPEC §4)", () => {
    for (const status of [LIVING, DECIDED, UNKNOWN]) {
      expect(livingWords(status)).not.toContain("%");
      expect(redactionNote(status)).not.toContain("%");
    }
  });

  it("tells a living person's reader what an export will withhold", () => {
    expect(redactionNote(LIVING)).toContain("withhold dates, places and quotations");
    expect(redactionNote(DECIDED)).toBe("");
    expect(redactionNote(UNKNOWN)).toBe("");
  });
});
