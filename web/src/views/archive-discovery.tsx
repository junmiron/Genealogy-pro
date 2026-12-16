/** Search the registered free archive providers (M3). */

import { FormEvent, useEffect, useState } from "react";

import {
  ApiError,
  ArchiveProvider,
  ArchiveSearchResult,
  fetchArchiveProviders,
  searchArchive,
} from "../lib/api";
import { useLocale } from "../lib/i18n";

export function ArchiveDiscovery() {
  const { t } = useLocale();
  const [providers, setProviders] = useState<ArchiveProvider[]>([]);
  const [provider, setProvider] = useState("openarchives");
  const [name, setName] = useState("");
  const [place, setPlace] = useState("");
  const [result, setResult] = useState<ArchiveSearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchArchiveProviders()
      .then((items) => {
        setProviders(items);
        if (items.length > 0) setProvider(items[0].provider_id);
      })
      .catch((exc: unknown) => setError(exc instanceof ApiError ? exc.message : String(exc)));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!name.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const found = await searchArchive(provider, {
        name: name.trim(),
        ...(place ? { event_place: place.trim() } : {}),
        limit: 25,
      });
      setResult(found);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : String(exc));
    } finally {
      setLoading(false);
    }
  }

  const terms = providers.find((item) => item.provider_id === provider);
  return (
    <section className="archive-discovery" aria-labelledby="archive-discovery-title">
      <h2 id="archive-discovery-title">{t("discovery.title")}</h2>
      {terms && (
        <p className="queue-note">
          {terms.display_name} · {terms.provider_tier} ·{" "}
          {t("discovery.tosReviewed", { date: terms.terms_checked_on })} ·{" "}
          <a href={terms.terms_url} target="_blank" rel="noreferrer">
            {t("discovery.terms")}
          </a>
        </p>
      )}
      <form onSubmit={submit}>
        <label>
          {t("discovery.name")}
          <input value={name} onChange={(event) => setName(event.target.value)} required />
        </label>
        <label>
          {t("discovery.eventPlace")}
          <input value={place} onChange={(event) => setPlace(event.target.value)} />
        </label>
        <button type="submit" disabled={loading || providers.length === 0}>
          {loading ? t("discovery.searching") : t("discovery.search")}
        </button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
      {result && (
        <div aria-live="polite">
          <p>
            {t("discovery.found", { total: result.total_found, shown: result.hits.length })}
          </p>
          {result.hits.map((hit) => (
            <article className="archive-hit" key={hit.reference}>
              <h3>{hit.person_name}{hit.role ? ` — ${hit.role}` : ""}</h3>
              <p>{[hit.event_type, hit.event_date, hit.event_place].filter(Boolean).join(" · ")}</p>
              <p>{hit.archive} · {hit.source_type ?? t("discovery.record")}</p>
              <a href={hit.url} target="_blank" rel="noreferrer">{t("discovery.open")}</a>
              <code>{hit.provider_id}:{hit.reference}</code>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
