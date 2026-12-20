/** How source coverage reads on screen (Task 1.17; SPEC §14 acceptance 1a).

Formatting only, and deliberately little of it. The headline is the server's string, unchanged: the
dashboard's first line is source coverage rather than a person count, and a browser that reworded it
would put a second voice on the same number. There is no percentage in this file - SPEC §10 bars
presenting a score as a probability, and a coverage ratio dressed as "11% sourced" is that same
mistake with a friendlier label. "4 of 35" is a count someone can check in the database.

The gap words and the next-step lines come from the server too (mapping doc §9's fixed vocabulary);
this file only decides the order they appear in.
*/

import type { Coverage, CoverageGap } from "../lib/api";
import { translate, type Locale } from "./i18n";

/** A person is missing nothing, which is the only case where the list says so. */
export function gapLine(gap: CoverageGap, locale: Locale = "en"): string {
  if (gap.gaps.length === 0) {
    return translate(locale, "coverage.format.noGap", { label: gap.label });
  }
  return translate(locale, "coverage.format.line", {
    label: gap.label,
    gaps: gap.gaps.join(", "),
  });
}

/** The cheapest thing to do next, exactly as the server phrased it. */
export function adviceLines(gap: CoverageGap): string[] {
  return gap.advice;
}

/** Who to open first: the unsourced person with the most missing legs is the one where a single
 * archive visit buys the most. */
export function firstActionable(gaps: CoverageGap[]): CoverageGap | null {
  return gaps.length === 0 ? null : gaps[0];
}

/** The dashboard's first line, taken from the API and not recomputed here. */
export function headlineLine(coverage: Coverage): string {
  return coverage.headline;
}

/** How many people are on the list at all, in words a panel can print next to the headline. */
export function gapCountLine(coverage: Coverage, locale: Locale = "en"): string {
  if (coverage.people_with_gaps === 0) {
    return translate(locale, "coverage.format.noGaps");
  }
  return translate(locale, "coverage.format.missing", { count: coverage.people_with_gaps });
}
