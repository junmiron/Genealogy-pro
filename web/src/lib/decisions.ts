/** Turn a reviewer's draft into the one request the server accepts (Task 1.12).

Kept separate from the view on purpose: the decision is the part SPEC §6 rule 1 cares about, and it
has to be testable without a browser. The view is wiring — this is the guard.

Two rules the UI must never be able to break, and can't, because they live here:
- no reason, no decision (SPEC §4: a conclusion with no stated basis is not a conclusion);
- a rejection carries no correction, because rejecting a suggestion endorses nothing — sending a
  "corrected value" alongside a `no` would write an endorsement the reviewer explicitly withheld.
*/

import type { Proposal } from "./api";
import { corrections, hasReason } from "./queue-format";

export type Endorsement = { value: string; eventDate: string };
export type Outcome = "accepted" | "rejected";
export type Decision = {
  note: string;
  correction?: { value?: string; event_date?: string };
};

/** A card opens with the model's own extraction in the endorsement fields. Editing is opt-in, so
 * "accept" by default means "accept as read" — the reviewer changes something only when they have
 * checked and found a misreading.
 */
export function endorsementOf(proposal: Proposal): Endorsement {
  return {
    value: proposal.value ?? "",
    eventDate: proposal.event_date ?? "",
  };
}

export function decisionFor(
  outcome: Outcome,
  proposal: Proposal,
  note: string,
  endorsement: Endorsement
): Decision | null {
  if (!hasReason(note)) {
    return null;
  }

  const correction =
    outcome === "accepted" ? corrections(proposal, endorsement.value, endorsement.eventDate) : undefined;

  return { note: note.trim(), correction };
}
