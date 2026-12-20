/** How a living verdict is said on screen (Task 2.1; AD-13, SPEC §4).

The server decides whether a person is living; this file only turns that decision into words. It
never recomputes the verdict and never prints a percentage: the two things SPEC §4 and §9 forbid the
browser to do. The wording is a separate module precisely so the sentence a researcher reads can be
tested without a browser (SPEC §11).
*/

import { LivingStatus } from "./api";
import { translate, type Locale, type MessageKey } from "./i18n";

const STATUS_KEYS: Record<string, MessageKey> = {
  living: "living.status.living",
  "not living": "living.status.notLiving",
  undecidable: "living.status.undecidable",
};

/** One line: the verdict, who made it, and why. The reason is never dropped, because a redaction
 * a researcher cannot question is a redaction they cannot trust. */
export function livingWords(living: LivingStatus, locale: Locale = "en"): string {
  const verdictKey = STATUS_KEYS[living.status];
  const verdict = verdictKey ? translate(locale, verdictKey) : living.status;
  const by =
    living.source === "the record"
      ? translate(locale, "living.byRecord")
      : translate(locale, "living.byRule");
  return translate(locale, "living.words", { verdict, by, reason: living.reason });
}

/** What a living person's page says about what an export will contain. Stated up front rather than
 * discovered in a downloaded file. */
export function redactionNote(living: LivingStatus, locale: Locale = "en"): string {
  if (living.status !== "living") return "";
  return translate(locale, "living.redactionNote");
}
