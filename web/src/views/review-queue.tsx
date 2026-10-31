/** The review queue screen (Task 1.12; SPEC §9 `web/`).

Everything here is a view over the API. There is no decision logic in the component: accept and
reject call the server and render whatever the server says happened. A UI that decided locally would
be a second place where a machine suggestion could become a conclusion, and SPEC §6 rule 1 allows
exactly one door.
*/

import { useEffect, useState } from "react";

import { acceptProposal, ApiError, fetchQueue, QueueEntry, rejectProposal } from "../lib/api";
import { decisionFor, endorsementOf, Endorsement, Outcome } from "../lib/decisions";
import { ProposalCard } from "../components/proposal-card";


export function ReviewQueue({ person }: { person?: string }) {
  const [entries, setEntries] = useState<QueueEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [endorsements, setEndorsements] = useState<Record<string, Endorsement>>({});
  const [decided, setDecided] = useState<Array<{ id: string; outcome: Outcome; note: string }>>([]);
  const [busy, setBusy] = useState<string | null>(null);

  // The queue is database state, not page state: refetch on mount and whenever the filter changes,
  // so a decision made in the CLI while this page sat open is not silently stale.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchQueue(person)
      .then((found) => {
        if (!cancelled) {
          setEntries(found);
          setEndorsements((current) => {
            const next = { ...current };
            for (const entry of found) {
              if (next[entry.proposal.id] === undefined) {
                next[entry.proposal.id] = endorsementOf(entry.proposal);
              }
            }
            return next;
          });
        }
      })
      .catch((exc: unknown) => {
        if (!cancelled) setError(exc instanceof ApiError ? exc.message : String(exc));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [person]);

  async function decide(entry: QueueEntry, outcome: Outcome): Promise<void> {
    // The guard is `decisionFor` in lib/decisions.ts, shared with the card: no reason, no decision,
    // and a rejection never carries a correction. The view adds no rules of its own.
    const decision = decisionFor(
      outcome,
      entry.proposal,
      reasons[entry.proposal.id] ?? "",
      endorsements[entry.proposal.id] ?? endorsementOf(entry.proposal)
    );
    if (decision === null) return;

    setBusy(entry.proposal.id);
    setError(null);
    try {
      await (outcome === "accepted"
        ? acceptProposal(entry.proposal.id, decision.note, decision.correction)
        : rejectProposal(entry.proposal.id, decision.note));
      setDecided((current) => [...current, { id: entry.proposal.id, outcome, note: decision.note }]);
      setEntries((current) => current.filter((item) => item.proposal.id !== entry.proposal.id));
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : String(exc));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="queue">
      <h1>Review queue</h1>
      <p className="queue-note">
        A machine read a page. Nothing below is a fact until you say so — accepting makes it a
        hypothesis, and the proof gate still has to agree.
      </p>

      {loading && <p>Loading the queue…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {!loading && entries.length === 0 && <p className="empty">Nothing waiting.</p>}

      {entries.map((entry) => (
        <ProposalCard
          key={entry.proposal.id}
          entry={entry}
          note={reasons[entry.proposal.id] ?? ""}
          value={(endorsements[entry.proposal.id] ?? endorsementOf(entry.proposal)).value}
          eventDate={(endorsements[entry.proposal.id] ?? endorsementOf(entry.proposal)).eventDate}
          busy={busy === entry.proposal.id}
          onNote={(value) => setReasons((current) => ({ ...current, [entry.proposal.id]: value }))}
          onValue={(value) =>
            setEndorsements((current) => ({
              ...current,
              [entry.proposal.id]: {
                ...current[entry.proposal.id] ?? endorsementOf(entry.proposal),
                value,
              },
            }))
          }
          onEventDate={(eventDate) =>
            setEndorsements((current) => ({
              ...current,
              [entry.proposal.id]: {
                ...current[entry.proposal.id] ?? endorsementOf(entry.proposal),
                eventDate,
              },
            }))
          }
          onAccept={() => decide(entry, "accepted")}
          onReject={() => decide(entry, "rejected")}
        />
      ))}

      {decided.length > 0 && (
        <ul className="decided">
          {decided.map((item) => (
            <li key={item.id}>
              {item.outcome} {item.id} — {item.note}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
