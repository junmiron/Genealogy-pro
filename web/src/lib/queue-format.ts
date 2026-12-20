/** Formatting rules for the queue, kept apart from the DOM so they can be tested without a browser.

The one rule worth writing down: a decision needs a reason. The server enforces it (SPEC §4 - a
conclusion with no stated basis is not a conclusion), and the UI enforcing it too is not redundancy
but the difference between a button that fails and a button that never offered to fail.
*/

import type { QueueEntry, Proposal } from "./api";
import { translate, type Locale } from "./i18n";
import { eventWords } from "./tree-format";

export function hasReason(note: string | undefined): boolean {
  return (note ?? "").trim().length > 0;
}

/** A model's confidence is a number on a transcription, not a proof score. Saying "91%" next to a
 * claim would read like the claim is 91% true, which SPEC §4 explicitly forbids: confidence bands
 * come from the gate, and the gate has not run yet. So the UI labels it as what it is. */
export function confidenceLabel(confidence: number | null, locale: Locale = "en"): string {
  if (confidence === null) {
    return translate(locale, "queue.format.noConfidence");
  }
  if (confidence >= 95) return translate(locale, "queue.format.verySure");
  if (confidence >= 80) return translate(locale, "queue.format.fairlySure");
  if (confidence >= 70) return translate(locale, "queue.format.unsure");
  return translate(locale, "queue.format.barely");
}

export function eventLabel(entry: QueueEntry, locale: Locale = "en"): string {
  const value = entry.proposal.value ?? translate(locale, "queue.format.noValue");
  const date = entry.proposal.event_date ?? translate(locale, "queue.format.noDate");
  return translate(locale, "queue.format.event", {
    type: eventWords(entry.proposal.claim_type, locale),
    value,
    date,
  });
}

export function pageLabel(entry: QueueEntry, locale: Locale = "en"): string {
  return entry.proposal.page_number === null
    ? ""
    : translate(locale, "queue.format.page", { page: entry.proposal.page_number });
}

/** What the reviewer actually changed, or nothing at all.

Only fields that differ from the model's extraction are sent. Posting an unchanged field would
record a correction that corrected nothing, and the audit trail would then show an edit nobody
made - noise that makes a provenance chain harder to trust than a plain accept.
*/
export function corrections(
  proposal: Proposal,
  value: string,
  eventDate: string
): { value?: string; event_date?: string } | undefined {
  const sent: { value?: string; event_date?: string } = {};
  const newValue = value.trim();
  const newDate = eventDate.trim();

  if (newValue && newValue !== (proposal.value ?? "").trim()) {
    sent.value = newValue;
  }
  if (newDate && newDate !== (proposal.event_date ?? "").trim()) {
    sent.event_date = newDate;
  }

  return Object.keys(sent).length > 0 ? sent : undefined;
}
