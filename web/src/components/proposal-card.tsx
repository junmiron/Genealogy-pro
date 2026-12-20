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
import { useLocale } from "../lib/i18n";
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
  const { t, locale } = useLocale();
  const reasonMissing = !hasReason(note);
  const page = pageLabel(entry, locale);
  const changed = corrections(entry.proposal, value, eventDate);

  return (
    <article className="proposal">
      <div className="proposal-head">
        <strong>{entry.person.label}</strong>
        <span>{eventLabel(entry, locale)}</span>
      </div>

      {/* pre-wrap keeps the source's line breaks and tabs: a pasted results table is only
          readable row by row, and collapsing it would put every passenger on one line. */}
      <blockquote style={{ whiteSpace: "pre-wrap" }}>{entry.proposal.extracted_text}</blockquote>

      {entry.proposal.match_status === "uncertain" && (
        <p className="uncertain-match">
          {t("proposal.uncertain")}
          {entry.proposal.match_reason ? `: ${entry.proposal.match_reason}` : ""}
        </p>
      )}

      <dl className="proposal-meta">
        <div>
          <dt>{t("proposal.source")}</dt>
          <dd>{entry.source.citation}</dd>
        </div>
        <div>
          <dt>{t("proposal.model")}</dt>
          <dd>
            {entry.proposal.model_id}
            {page ? `, ${page}` : ""}
          </dd>
        </div>
        <div>
          <dt>{t("proposal.readingConfidence")}</dt>
          <dd>{confidenceLabel(entry.proposal.confidence, locale)}</dd>
        </div>
      </dl>

      <div className="endorsement">
        <span>{t("proposal.endorse")}</span>
        <label>
          <span>{t("proposal.value")}</span>
          <input
            type="text"
            value={value}
            onChange={(event) => onValue(event.target.value)}
            aria-label={t("proposal.valueAria", { name: entry.person.label })}
          />
        </label>
        <label>
          <span>{t("proposal.date")}</span>
          <input
            type="text"
            value={eventDate}
            onChange={(event) => onEventDate(event.target.value)}
            aria-label={t("proposal.dateAria")}
          />
        </label>
        {changed && <span className="hint">{t("proposal.correctedHint")}</span>}
      </div>

      <label className="reason">
        <span>{t("proposal.why")}</span>
        <textarea
          value={note}
          onChange={(event) => onNote(event.target.value)}
          placeholder={t("proposal.whyPlaceholder")}
        />
      </label>

      <div className="actions">
        <button type="button" disabled={reasonMissing || busy} onClick={onAccept}>
          {t("proposal.accept")}
        </button>
        <button type="button" disabled={reasonMissing || busy} onClick={onReject}>
          {t("proposal.reject")}
        </button>
        {busy && <span className="busy">{t("proposal.deciding")}</span>}
        {reasonMissing && !busy && <span className="hint">{t("proposal.reasonRequired")}</span>}
      </div>
    </article>
  );
}
