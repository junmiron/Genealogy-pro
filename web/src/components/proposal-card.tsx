/** One suggestion, rendered for a person to decide on (Task 1.12).

Rendered from a `QueueEntry` only — no fetching, no deciding. The card's whole job is to show the
model's words next to the citation they came from and to make it impossible to click Accept or
Reject without having written a reason (SPEC §4: a decision with no recorded reason is not a
decision). The wording is deliberately plain: the numbers here are a model's reading confidence, not
proof, and the card says so rather than letting a bare percentage imply otherwise.

The value and date are editable because a reviewer who spots a misread should endorse the corrected
fact rather than the misreading. The model's own words stay in the blockquote untouched, so the
record still shows what the machine actually said — the correction is what the human endorses, not
what the model wrote.
*/

import { QueueEntry } from "../lib/api";
import { confidenceLabel, corrections, eventLabel, hasReason, pageLabel } from "../lib/queue-format";

export function ProposalCard({
  entry,
  note,
  value,
  eventDate,
  busy,
  onNote,
  onValue,
  onEventDate,
  onAccept,
  onReject,
}: {
  entry: QueueEntry;
  note: string;
  value: string;
  eventDate: string;
  busy: boolean;
  onNote: (value: string) => void;
  onValue: (value: string) => void;
  onEventDate: (value: string) => void;
  onAccept: () => void;
  onReject: () => void;
}) {
  const reasonMissing = !hasReason(note);
  const page = pageLabel(entry);
  const changed = corrections(entry.proposal, value, eventDate);

  return (
    <article className="proposal">
      <div className="proposal-head">
        <strong>{entry.person.label}</strong>
        <span>{eventLabel(entry)}</span>
      </div>

      {/* pre-wrap keeps the source's line breaks and tabs: a pasted results table is only
          readable row by row, and collapsing it would put every passenger on one line. */}
      <blockquote style={{ whiteSpace: "pre-wrap" }}>{entry.proposal.extracted_text}</blockquote>

      {entry.proposal.match_status === "uncertain" && (
        <p className="uncertain-match">
          Uncertain match
          {entry.proposal.match_reason ? `: ${entry.proposal.match_reason}` : ""}
        </p>
      )}

      <dl className="proposal-meta">
        <div>
          <dt>Source</dt>
          <dd>{entry.source.citation}</dd>
        </div>
        <div>
          <dt>Model</dt>
          <dd>
            {entry.proposal.model_id}
            {page ? `, ${page}` : ""}
          </dd>
        </div>
        <div>
          <dt>Reading confidence</dt>
          <dd>{confidenceLabel(entry.proposal.confidence)}</dd>
        </div>
      </dl>

      <div className="endorsement">
        <span>Endorse</span>
        <label>
          <span>Value</span>
          <input
            type="text"
            value={value}
            onChange={(event) => onValue(event.target.value)}
            aria-label={`Value to endorse for ${entry.person.label}`}
          />
        </label>
        <label>
          <span>Date</span>
          <input
            type="text"
            value={eventDate}
            onChange={(event) => onEventDate(event.target.value)}
            aria-label="Date to endorse"
          />
        </label>
        {changed && (
          <span className="hint">corrected before accepting; the model's words stay above</span>
        )}
      </div>

      <label className="reason">
        <span>Why — in your own words</span>
        <textarea
          value={note}
          onChange={(event) => onNote(event.target.value)}
          placeholder="What did you check, and against what?"
        />
      </label>

      <div className="actions">
        <button type="button" disabled={reasonMissing || busy} onClick={onAccept}>
          Accept as evidence
        </button>
        <button type="button" disabled={reasonMissing || busy} onClick={onReject}>
          Reject
        </button>
        {busy && <span className="busy">deciding…</span>}
        {reasonMissing && !busy && <span className="hint">a reason is required</span>}
      </div>
    </article>
  );
}
