/** How a filed disagreement reads on screen (Task 1.15; SPEC §14 acceptance 5).

Formatting only. Severity comes from the server as the word the comparison produced — *contradictory*
or *plausible* — so the browser cannot invent a scale, and there is no percentage anywhere in this
file: SPEC §10 forbids presenting confidence as a probability, and a "how bad is this conflict"
number would be the same mistake with a different label. Both sides are always printed. A conflict
somebody settled is kept in the list and marked, because SPEC §12 says contradictions are never
deleted.
*/

import type { Conflict, ConflictSide, SweepReport } from "../lib/api";

/** The field the disagreement is about, in the words a genealogist uses. */
const FIELD_WORDS: Record<string, string> = {
  birth_date: "birth date",
  birth_place: "birth place",
  death_date: "death date",
  death_place: "death place",
  mother: "who the mother is",
  father: "who the father is",
  parent_position: "who holds a parent position",
};

export function fieldWord(fieldName: string): string {
  return FIELD_WORDS[fieldName] ?? fieldName;
}

/** One side, with the documents behind it. A side with no document says so, because an assertion
 * with nothing quoted for it is the thing a reviewer needs to see first. */
export function sideLine(side: ConflictSide): string {
  const who = side.owner === "conclusion" ? "a conclusion" : "an extract read";
  if (side.sources.length === 0) {
    return `${side.assertion} — ${who}, cited by no extract`;
  }
  return `${side.assertion} — ${who}, from ${side.sources.join(", ")}`;
}

export function outcomeLine(conflict: Conflict): string {
  if (!conflict.resolved) {
    return "still blocking proof";
  }
  // The server already words the outcome; re-spelling it here would give a browser panel and a
  // terminal two descriptions of one adjudication.
  const basis = conflict.outcome_label ?? "settled";
  if (conflict.preferred_side !== null) {
    return `${basis}; side ${conflict.preferred_side} was preferred`;
  }
  return basis;
}

/** One conflict as a sentence a person can read without opening anything else. */
export function conflictLine(conflict: Conflict): string {
  return `${conflict.subject_label}: ${fieldWord(conflict.field_name)} — ${conflict.severity}. ${conflict.explanation}`;
}

/** What a sweep did, in the counts a researcher can check against their own reading. */
export function sweepLine(report: SweepReport): string {
  const parts = [
    `swept ${report.claims_swept} live conclusion${report.claims_swept === 1 ? "" : "s"}`,
    `${report.conflicts_found} disagreement${report.conflicts_found === 1 ? "" : "s"} found`,
    `${report.filed} filed`,
  ];
  if (report.already_on_file > 0) {
    parts.push(`${report.already_on_file} already on file`);
  }
  return parts.join(", ") + (report.notes.length > 0 ? ` (${report.notes.join("; ")})` : "");
}
