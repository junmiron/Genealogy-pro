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
import { useLocale } from "../lib/i18n";
import { bandWords } from "../lib/tree-format";

export function IdentityQueue({ person }: { person?: string }) {
  const { t, locale } = useLocale();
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
      setError(t("identity.reasonRequired"));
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
          ? t("identity.recorded")
          : t("identity.recordedNoMerge", { outcome: result.outcome })
      );
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : String(exc));
    } finally {
      setBusy(null);
    }
  }

  function signalLabel(signal: string): string {
    const keys: Record<string, "identity.signal.parents" | "identity.signal.name" | "identity.signal.birth_year" | "identity.signal.birth_place" | "identity.signal.spouse" | "identity.signal.death_year" | "identity.signal.death_place"> = {
      parents: "identity.signal.parents",
      name: "identity.signal.name",
      birth_year: "identity.signal.birth_year",
      birth_place: "identity.signal.birth_place",
      spouse: "identity.signal.spouse",
      death_year: "identity.signal.death_year",
      death_place: "identity.signal.death_place",
    };
    const key = keys[signal];
    return key ? t(key) : signal.replaceAll("_", " ");
  }

  return (
    <section className="queue identity-queue" aria-labelledby="identity-queue-title">
      <h2 id="identity-queue-title">{t("identity.title")}</h2>
      <p className="queue-note">{t("identity.note")}</p>
      {loading && <p>{t("identity.loading")}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {message && <p role="status">{message}</p>}
      {!loading && entries.length === 0 && <p className="empty">{t("identity.empty")}</p>}
      {entries.map(({ candidate, person_a: personA, person_b: personB }) => (
        <article className="identity-card" key={candidate.id}>
          <h3>{personA.label} ↔ {personB.label}</h3>
          <p>
            {bandWords(candidate.band, locale)} · {t("identity.score")} {candidate.score} ·{" "}
            {candidate.provider_id}
          </p>
          <p>
            <code>{t("identity.sourceRecord", { ref: candidate.source_reference })}</code>
          </p>
          <p>{candidate.reason}</p>
          <dl>
            {Object.entries(candidate.signals).map(([signal, value]) => (
              <div key={signal}>
                <dt>{signalLabel(signal)}</dt>
                <dd>{value.toFixed(2)}</dd>
              </div>
            ))}
          </dl>
          <label>
            {t("identity.decisionReason")}
            <textarea
              value={notes[candidate.id] ?? ""}
              onChange={(event) =>
                setNotes((current) => ({ ...current, [candidate.id]: event.target.value }))
              }
            />
          </label>
          <div className="decision-actions">
            <button disabled={busy === candidate.id} onClick={() => decide({ candidate, person_a: personA, person_b: personB }, "confirm")}>
              {t("identity.confirm")}
            </button>
            <button disabled={busy === candidate.id} onClick={() => decide({ candidate, person_a: personA, person_b: personB }, "reject")}>
              {t("identity.reject")}
            </button>
          </div>
        </article>
      ))}
    </section>
  );
}
