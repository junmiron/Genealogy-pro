import { useEffect, useState } from "react";
import {
  createCustomSource,
  CustomSource,
  deleteCustomSource,
  fetchCustomSources,
} from "../lib/api";
import { ConfirmDialog } from "./dialog";
import { useLocale } from "../lib/i18n";

export function CustomSourcesPanel() {
  const { t } = useLocale();
  const [sources, setSources] = useState<CustomSource[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [pendingDelete, setPendingDelete] = useState<CustomSource | null>(null);

  // Form state
  const [name, setName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [urlTemplate, setUrlTemplate] = useState("");
  const [country, setCountry] = useState("ES");
  const [recordTypes, setRecordTypes] = useState("civil,parish");
  const [tier, setTier] = useState(1);
  const [description, setDescription] = useState("");

  // Live tester
  const [testSurname, setTestSurname] = useState("Miron");
  const [testGivenName, setTestGivenName] = useState("Arnoldo");

  async function loadSources() {
    setLoading(true);
    setError("");
    try {
      const data = await fetchCustomSources();
      setSources(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("sources.loadError"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadSources();
  }, []);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !baseUrl.trim() || !urlTemplate.trim()) {
      setError(t("sources.required"));
      return;
    }
    setError("");
    setSuccess("");
    try {
      const types = recordTypes
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await createCustomSource({
        name: name.trim(),
        base_url: baseUrl.trim(),
        search_url_template: urlTemplate.trim(),
        country: country.trim().toUpperCase(),
        record_types: types,
        tier: Number(tier),
        description: description.trim(),
      });
      setSuccess(t("sources.added", { name }));
      setName("");
      setBaseUrl("");
      setUrlTemplate("");
      setDescription("");
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("sources.saveError"));
    }
  }

  async function handleDelete(id: string, sourceName: string) {
    setPendingDelete(null);
    setError("");
    try {
      await deleteCustomSource(id);
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("sources.deleteError", { name: sourceName }));
    }
  }

  const previewUrl = urlTemplate
    ? urlTemplate
        .replace("{surname}", encodeURIComponent(testSurname))
        .replace("{given_name}", encodeURIComponent(testGivenName))
    : "";

  return (
    <section className="custom-sources-panel" aria-label={t("sources.aria")}>
      <div className="panel-header">
        <h2>{t("sources.title")}</h2>
        <p className="panel-subtitle">{t("sources.subtitle")}</p>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {success && <div className="success-banner">{success}</div>}

      <div className="sources-container">
        <div className="sources-list-card">
          <h3>{t("sources.configured", { count: sources.length })}</h3>
          {loading && <p>{t("sources.loading")}</p>}
          {!loading && sources.length === 0 && (
            <p className="empty-note">{t("sources.empty")}</p>
          )}
          <ul className="custom-sources-list">
            {sources.map((s) => (
              <li key={s.id} className="source-item">
                <div className="source-header">
                  <strong>{s.name}</strong>
                  <span className="source-country-badge">{s.country || "GLOBAL"}</span>
                  <span className="source-tier-badge">{t("sources.tier", { tier: s.tier })}</span>
                </div>
                <div className="source-meta">
                  <a href={s.base_url} target="_blank" rel="noreferrer" className="source-link">
                    {s.base_url}
                  </a>
                  <p className="source-desc">{s.description || t("sources.noDescription")}</p>
                  <p className="source-template">
                    <code>{s.search_url_template}</code>
                  </p>
                  <div className="source-types">
                    {s.record_types.map((t) => (
                      <span key={t} className="record-tag">
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-delete"
                  onClick={() => setPendingDelete(s)}
                >
                  {t("sources.delete")}
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="sources-form-card">
          <h3>{t("sources.addTitle")}</h3>
          <form onSubmit={handleAdd} className="source-form">
            <label>
              <span>{t("sources.name")}</span>
              <input
                type="text"
                placeholder={t("sources.namePlaceholder")}
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </label>

            <label>
              <span>{t("sources.baseUrl")}</span>
              <input
                type="url"
                placeholder="https://pares.cultura.gob.es/"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                required
              />
            </label>

            <label>
              <span>{t("sources.urlTemplate")}</span>
              <input
                type="text"
                placeholder="https://pares.cultura.gob.es/search?q={surname}+{given_name}"
                value={urlTemplate}
                onChange={(e) => setUrlTemplate(e.target.value)}
                required
              />
            </label>

            <div className="form-row">
              <label>
                <span>{t("sources.country")}</span>
                <input
                  type="text"
                  maxLength={2}
                  style={{ textTransform: "uppercase" }}
                  placeholder="ES"
                  value={country}
                  onChange={(e) => setCountry(e.target.value)}
                />
              </label>

              <label>
                <span>{t("sources.tierLabel")}</span>
                <select value={tier} onChange={(e) => setTier(Number(e.target.value))}>
                  <option value={1}>{t("sources.tier1")}</option>
                  <option value={2}>{t("sources.tier2")}</option>
                  <option value={3}>{t("sources.tier3")}</option>
                  <option value={4}>{t("sources.tier4")}</option>
                </select>
              </label>
            </div>

            <label>
              <span>{t("sources.recordTypes")}</span>
              <input
                type="text"
                placeholder={t("sources.recordTypesPlaceholder")}
                value={recordTypes}
                onChange={(e) => setRecordTypes(e.target.value)}
              />
            </label>

            <label>
              <span>{t("sources.description")}</span>
              <textarea
                rows={2}
                placeholder={t("sources.descriptionPlaceholder")}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>

            {urlTemplate && (
              <div className="url-preview-box">
                <h4>{t("sources.previewTitle")}</h4>
                <div className="preview-inputs">
                  <input
                    type="text"
                    placeholder={t("sources.surname")}
                    value={testSurname}
                    onChange={(e) => setTestSurname(e.target.value)}
                  />
                  <input
                    type="text"
                    placeholder={t("sources.givenName")}
                    value={testGivenName}
                    onChange={(e) => setTestGivenName(e.target.value)}
                  />
                </div>
                <p className="preview-url">
                  <strong>{t("sources.generatedLink")}</strong>{" "}
                  <a href={previewUrl} target="_blank" rel="noreferrer">
                    {previewUrl}
                  </a>
                </p>
              </div>
            )}

            <button type="submit" className="btn-primary">
              {t("sources.save")}
            </button>
          </form>
        </div>
      </div>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={t("sources.deleteTitle")}
        message={t("sources.deleteMessage", { name: pendingDelete?.name ?? "" })}
        confirmLabel={t("sources.confirmDelete")}
        danger
        onConfirm={() => {
          if (pendingDelete) handleDelete(pendingDelete.id, pendingDelete.name);
        }}
        onCancel={() => setPendingDelete(null)}
      />
    </section>
  );
}
