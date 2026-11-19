/** Human review for source-backed identity suggestions (M3).

The UI presents the deterministic band and source reference, then records a human decision through
the API. Confirmation never merges Person rows; the response says so explicitly.
*/

import { useEffect, useState } from "react";

import {
  ApiError,
  decideIdentityCandidate,
  fetchIdentityQueue,
  IdentityQueueEntry,
} from "../lib/api";

export function IdentityQueue({ person }: { person?: string }) {
  const [entries, setEntries] = useState<IdentityQueueEntry[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchIdentityQueue(person)
      .then((result) => {
        if (!cancelled) setEntries(result);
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

  async function decide(entry: IdentityQueueEntry, outcome: "confirm" | "reject"): Promise<void> {
    const note = notes[entry.candidate.id]?.trim() ?? "";
    if (!note) {
      setError("Add a reason before recording this identity decision.");
      return;
    }
    setBusy(entry.candidate.id);
    setError(null);
    setMessage(null);
    try {
      const result = await decideIdentityCandidate(entry.candidate.id, outcome, note);
      setEntries((current) => current.filter((item) => item.candidate.id !== entry.candidate.id));
      setMessage(
        result.people_merged
          ? "Decision recorded."
          : `Decision recorded (${result.outcome}); the two Person records were not merged.`
      );
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : String(exc));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="queue identity-queue" aria-labelledby="identity-queue-title">
      <h2 id="identity-queue-title">Identity review</h2>
      <p className="queue-note">
        Source-backed matches are suggestions. A confirmation records your decision; it does not
        merge or delete people.
      </p>
      {loading && <p>Loading identity candidates…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {message && <p role="status">{message}</p>}
      {!loading && entries.length === 0 && <p className="empty">Nothing waiting.</p>}
      {entries.map(({ candidate, person_a: personA, person_b: personB }) => (
        <article className="identity-card" key={candidate.id}>
          <h3>{personA.label} ↔ {personB.label}</h3>
          <p>
            {candidate.band.replaceAll("_", " ")} · score {candidate.score} · {candidate.provider_id}
          </p>
          <p>
            <code>Source record: {candidate.source_reference}</code>
          </p>
          <p>{candidate.reason}</p>
          <dl>
            {Object.entries(candidate.signals).map(([signal, value]) => (
              <div key={signal}>
                <dt>{signal.replaceAll("_", " ")}</dt>
                <dd>{value.toFixed(2)}</dd>
              </div>
            ))}
          </dl>
          <label>
            Decision reason
            <textarea
              value={notes[candidate.id] ?? ""}
              onChange={(event) =>
                setNotes((current) => ({ ...current, [candidate.id]: event.target.value }))
              }
            />
          </label>
          <div className="decision-actions">
            <button disabled={busy === candidate.id} onClick={() => decide({ candidate, person_a: personA, person_b: personB }, "confirm")}>
              Confirm match
            </button>
            <button disabled={busy === candidate.id} onClick={() => decide({ candidate, person_a: personA, person_b: personB }, "reject")}>
              Reject match
            </button>
          </div>
        </article>
      ))}
    </section>
  );
}
