/** How a filed disagreement reads on screen (Task 1.15; SPEC §14 acceptance 5).

Formatting only. Severity comes from the server as the word the comparison produced - *contradictory*
or *plausible* - so the browser cannot invent a scale, and there is no percentage anywhere in this
file: SPEC §10 forbids presenting confidence as a probability, and a "how bad is this conflict"
number would be the same mistake with a different label. Both sides are always printed. A conflict
somebody settled is kept in the list and marked, because SPEC §12 says contradictions are never
deleted.
*/

import type { Conflict, ConflictSide, SweepReport } from "../lib/api";
import { translate, type Locale, type MessageKey } from "./i18n";

const FIELD_KEYS: Record<string, MessageKey> = {
  birth_date: "conflict.format.field.birth_date",
  birth_place: "conflict.format.field.birth_place",
  death_date: "conflict.format.field.death_date",
  death_place: "conflict.format.field.death_place",
  mother: "conflict.format.field.mother",
  father: "conflict.format.field.father",
  parent_position: "conflict.format.field.parent_position",
};

const SEVERITY_KEYS: Record<string, MessageKey> = {
  major: "conflict.severity.major",
  minor: "conflict.severity.minor",
  contradictory: "conflict.severity.contradictory",
  plausible: "conflict.severity.plausible",
};

function tr(locale: Locale, key: MessageKey, params?: Record<string, string | number>): string {
  return translate(locale, key, params);
}

/** The field the disagreement is about, in the words a genealogist uses. */
export function fieldWord(fieldName: string, locale: Locale = "en"): string {
  const key = FIELD_KEYS[fieldName];
  return key ? tr(locale, key) : fieldName;
}

export function severityWord(severity: string, locale: Locale = "en"): string {
  const key = SEVERITY_KEYS[severity.toLowerCase()];
  return key ? tr(locale, key) : severity;
}

/** One side, with the documents behind it. A side with no document says so, because an assertion
 * with nothing quoted for it is the thing a reviewer needs to see first. */
export function sideLine(side: ConflictSide, locale: Locale = "en"): string {
  const who =
    side.owner === "conclusion"
      ? tr(locale, "conflict.format.sideConclusion")
      : tr(locale, "conflict.format.sideExtract");
  if (side.sources.length === 0) {
    return tr(locale, "conflict.format.sideNoSources", { assertion: side.assertion, who });
  }
  return tr(locale, "conflict.format.sideSources", {
    assertion: side.assertion,
    who,
    sources: side.sources.join(", "),
  });
}

export function outcomeLine(conflict: Conflict, locale: Locale = "en"): string {
  if (!conflict.resolved) {
    return tr(locale, "conflict.format.blocking");
  }
  // The server already words the outcome; re-spelling it here would give a browser panel and a
  // terminal two descriptions of one adjudication.
  const basis = conflict.outcome_label ?? tr(locale, "conflict.format.settled");
  if (conflict.preferred_side !== null) {
    return tr(locale, "conflict.format.preferredSide", {
      basis,
      side: conflict.preferred_side,
    });
  }
  return basis;
}

/** One conflict as a sentence a person can read without opening anything else. */
export function conflictLine(conflict: Conflict, locale: Locale = "en"): string {
  return tr(locale, "conflict.format.line", {
    subject: conflict.subject_label,
    field: fieldWord(conflict.field_name, locale),
    severity: severityWord(conflict.severity, locale),
    explanation: conflict.explanation,
  });
}

/** What a sweep did, in the counts a researcher can check against their own reading. */
export function sweepLine(report: SweepReport, locale: Locale = "en"): string {
  const parts = [
    tr(
      locale,
      report.claims_swept === 1 ? "conflict.format.sweptOne" : "conflict.format.sweptMany",
      { count: report.claims_swept }
    ),
    tr(
      locale,
      report.conflicts_found === 1 ? "conflict.format.foundOne" : "conflict.format.foundMany",
      { count: report.conflicts_found }
    ),
    tr(locale, "conflict.format.filed", { count: report.filed }),
  ];
  if (report.already_on_file > 0) {
    parts.push(tr(locale, "conflict.format.alreadyOnFile", { count: report.already_on_file }));
  }
  return parts.join(", ") + (report.notes.length > 0 ? ` (${report.notes.join("; ")})` : "");
}
