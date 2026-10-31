/** Formatting rules for the queue, kept apart from the DOM so they can be tested without a browser.

The one rule worth writing down: a decision needs a reason. The server enforces it (SPEC §4 — a
conclusion with no stated basis is not a conclusion), and the UI enforcing it too is not redundancy
but the difference between a button that fails and a button that never offered to fail.
*/

import type { QueueEntry, Proposal } from "./api";

export function hasReason(note: string | undefined): boolean {
  return (note ?? "").trim().length > 0;
}

/** A model's confidence is a number on a transcription, not a proof score. Saying "91%" next to a
 * claim would read like the claim is 91% true, which SPEC §4 explicitly forbids: confidence bands
 * come from the gate, and the gate has not run yet. So the UI labels it as what it is. */
export function confidenceLabel(confidence: number | null): string {
  if (confidence === null) {
    return "no confidence reported";
  }
  if (confidence >= 95) return "model very sure of the reading";
  if (confidence >= 80) return "model fairly sure of the reading";
  if (confidence >= 70) return "model unsure of the reading";
  return "model barely legible reading";
}

export function eventLabel(entry: QueueEntry): string {
  const value = entry.proposal.value ?? "no value extracted";
  const date = entry.proposal.event_date ?? "no date extracted";
  return `${entry.proposal.claim_type}: ${value} (${date})`;
}

export function pageLabel(entry: QueueEntry): string {
  return entry.proposal.page_number === null ? "" : `page ${entry.proposal.page_number}`;
}

/** What the reviewer actually changed, or nothing at all.

Only fields that differ from the model's extraction are sent. Posting an unchanged field would
record a correction that corrected nothing, and the audit trail would then show an edit nobody
made — noise that makes a provenance chain harder to trust than a plain accept.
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
