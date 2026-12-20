/** The coverage panel prints the server's report and adds nothing (Task 1.17; SPEC §14 acceptance 1a).

Rendered with `react-dom/server` like the other panels. What these tests pin: the headline is the
server's sentence, not a person count; there is no percentage in the markup; a person with a tree
citation is still on the gap list, because SPEC §5 says a tree is not proof; and the panel offers no
button that changes anything, because it decides nothing.
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";

import { describe, expect, it } from "vitest";

import type { Coverage } from "../lib/api";
import { CoveragePanel } from "./coverage-panel";
import { adviceLines, gapCountLine, gapLine, headlineLine } from "../lib/coverage-format";

const REPORT: Coverage = {
  headline:
    "source coverage: 4 of 35 people have a conclusion backed by a source this tool can treat " +
    "as proof; 31 do not",
  total_people: 35,
  people_with_any_source: 34,
  people_with_authority_source: 4,
  people_with_gaps: 31,
  gaps: [
    {
      person_id: "PER-1",
      label: "Manuel Sanchez",
      gaps: ["no_source", "no_birth_date", "no_death_record", "no_place"],
      advice: [
        "find one primary source (civil or parish record) naming this person",
        "establish the parish or municipality of origin, then look for the birth entry",
      ],
    },
    {
      person_id: "PER-2",
      label: "Rosa Seoane",
      gaps: ["no_death_record"],
      advice: ["find the death or burial record, at Ourense if that is where she lived"],
    },
  ],
};

describe("the headline", () => {
  it("is the server's sentence, printed as-is", () => {
    expect(headlineLine(REPORT)).toBe(REPORT.headline);
  });

  it("is coverage, not a person count", () => {
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={REPORT} /></LocaleProvider>);
    expect(markup).toContain("source coverage: 4 of 35");
    // "35 people" alone would be the count the SPEC says not to lead with.
    expect(markup).not.match(/<h2>35 people/i);
  });

  it("contains no percentage, in the headline or anywhere else", () => {
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={REPORT} /></LocaleProvider>);
    expect(markup.includes("%")).toBe(false);
  });

  it("says plainly when there is nothing loaded", () => {
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={null} /></LocaleProvider>);
    expect(markup).toContain("Nothing loaded yet");
  });
});

describe("the gap list", () => {
  it("names every gap of the person at the top", () => {
    expect(gapLine(REPORT.gaps[0])).toBe(
      "Manuel Sanchez — no_source, no_birth_date, no_death_record, no_place"
    );
  });

  it("puts the next step under each person", () => {
    expect(adviceLines(REPORT.gaps[0]).length).toBe(2);
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={REPORT} /></LocaleProvider>);
    expect(markup).toContain("find one primary source");
    expect(markup).toContain("establish the parish or municipality of origin");
  });

  it("lists a tree-cited person as unsourced, not as sourced", () => {
    const treeOnly: Coverage = {
      headline:
        "source coverage: 0 of 1 people have a conclusion backed by a source this tool can " +
        "treat as proof; 1 do not",
      total_people: 1,
      people_with_any_source: 1,
      people_with_authority_source: 0,
      people_with_gaps: 1,
      gaps: [
        {
          person_id: "PER-9",
          label: "A relative from a tree",
          gaps: ["no_source"],
          advice: ["find one primary source (civil or parish record) naming this person"],
        },
      ],
    };
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={treeOnly} /></LocaleProvider>);
    expect(markup).toContain("A relative from a tree");
    expect(markup).toContain("no_source");
  });

  it("counts the rows the panel did not show", () => {
    const truncated: Coverage = { ...REPORT, gaps: REPORT.gaps.slice(1) };
    expect(gapCountLine(truncated)).toBe("31 person(s) missing something");
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={truncated} /></LocaleProvider>);
    // React's server renderer splits the number from the text, so check the two parts.
    expect(markup).toContain("30 more not shown");
  });

  it("says so when nobody has a gap", () => {
    const clean: Coverage = {
      headline: "source coverage: 2 of 2 people have a conclusion backed by proof-grade source",
      total_people: 2,
      people_with_any_source: 2,
      people_with_authority_source: 2,
      people_with_gaps: 0,
      gaps: [],
    };
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={clean} /></LocaleProvider>);
    expect(markup).toContain("Every person in the database has a source");
  });
});

describe("the panel takes no decisions", () => {
  it("offers no button and no control", () => {
    const markup = renderToString(<LocaleProvider initialLocale="en"><CoveragePanel coverage={REPORT} /></LocaleProvider>);
    expect(markup.includes("<button")).toBe(false);
    expect(markup.includes("<input")).toBe(false);
  });
});
