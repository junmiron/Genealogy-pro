/** How a living verdict is said on screen (Task 2.1; AD-13, SPEC §4).

The server decides whether a person is living; this file only turns that decision into words. It
never recomputes the verdict and never prints a percentage: the two things SPEC §4 and §9 forbid the
browser to do. The wording is a separate module precisely so the sentence a researcher reads can be
tested without a browser (SPEC §11).
*/

import { LivingStatus } from "./api";

const STATUS_WORDS: Record<string, string> = {
  living: "Flagged living",
  "not living": "Not living",
  undecidable: "Living status undecidable",
};

/** One line: the verdict, who made it, and why. The reason is never dropped, because a redaction
 * a researcher cannot question is a redaction they cannot trust. */
export function livingWords(living: LivingStatus): string {
  const verdict = STATUS_WORDS[living.status] ?? living.status;
  const by = living.source === "the record" ? "a person decided" : "the rule inferred";
  return `${verdict} — ${by}: ${living.reason}`;
}

/** What a living person's page says about what an export will contain. Stated up front rather than
 * discovered in a downloaded file. */
export function redactionNote(living: LivingStatus): string {
  if (living.status !== "living") return "";
  return "Exports of this person withhold dates, places and quotations (AD-13). " +
    "`gpro gedcom export --include-living` writes them.";
}
