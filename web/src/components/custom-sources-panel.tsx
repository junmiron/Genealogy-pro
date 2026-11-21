import { useEffect, useState } from "react";
import {
  createCustomSource,
  CustomSource,
  deleteCustomSource,
  fetchCustomSources,
} from "../lib/api";

export function CustomSourcesPanel() {
  const [sources, setSources] = useState<CustomSource[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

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
      setError(err instanceof Error ? err.message : "Error cargando fuentes web");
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
      setError("Nombre, URL base y plantilla de búsqueda son obligatorios.");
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
      setSuccess(`Fuente "${name}" agregada exitosamente.`);
      setName("");
      setBaseUrl("");
      setUrlTemplate("");
      setDescription("");
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error guardando fuente");
    }
  }

  async function handleDelete(id: string, sourceName: string) {
    if (!confirm(`¿Eliminar fuente "${sourceName}"?`)) return;
    setError("");
    try {
      await deleteCustomSource(id);
      await loadSources();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error eliminando fuente");
    }
  }

  const previewUrl = urlTemplate
    ? urlTemplate
        .replace("{surname}", encodeURIComponent(testSurname))
        .replace("{given_name}", encodeURIComponent(testGivenName))
    : "";

  return (
    <section className="custom-sources-panel" aria-label="custom web sources">
      <div className="panel-header">
        <h2>🌐 Fuentes Web de Investigación Adicionales</h2>
        <p className="panel-subtitle">
          Agregue repositorios, archivos parroquiales o registros gubernamentales abiertos fuera de los packs
          por país.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {success && <div className="success-banner">{success}</div>}

      <div className="sources-container">
        <div className="sources-list-card">
          <h3>Fuentes Configuradas ({sources.length})</h3>
          {loading && <p>Cargando fuentes...</p>}
          {!loading && sources.length === 0 && (
            <p className="empty-note">
              No hay fuentes manuales agregadas aún. Complete el formulario para incorporar archivos estatales,
              portales parroquiales o índices de inmigración.
            </p>
          )}
          <ul className="custom-sources-list">
            {sources.map((s) => (
              <li key={s.id} className="source-item">
                <div className="source-header">
                  <strong>{s.name}</strong>
                  <span className="source-country-badge">{s.country || "GLOBAL"}</span>
                  <span className="source-tier-badge">Tier {s.tier}</span>
                </div>
                <div className="source-meta">
                  <a href={s.base_url} target="_blank" rel="noreferrer" className="source-link">
                    {s.base_url}
                  </a>
                  <p className="source-desc">{s.description || "Sin descripción"}</p>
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
                  onClick={() => handleDelete(s.id, s.name)}
                >
                  Eliminar
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="sources-form-card">
          <h3>+ Agregar Nueva Fuente Web</h3>
          <form onSubmit={handleAdd} className="source-form">
            <label>
              <span>Nombre del Portal o Archivo:</span>
              <input
                type="text"
                placeholder="ej. PARES Portal de Archivos Españoles"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </label>

            <label>
              <span>URL Base:</span>
              <input
                type="url"
                placeholder="https://pares.cultura.gob.es/"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                required
              />
            </label>

            <label>
              <span>Plantilla de Búsqueda (use &#123;surname&#125; y &#123;given_name&#125;):</span>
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
                <span>País (ISO 2):</span>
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
                <span>Nivel de Evidencia (Tier):</span>
                <select value={tier} onChange={(e) => setTier(Number(e.target.value))}>
                  <option value={1}>Tier 1 - Primario / Oficial</option>
                  <option value={2}>Tier 2 - Índice / Registro Civil</option>
                  <option value={3}>Tier 3 - Transcripción</option>
                  <option value={4}>Tier 4 - Portal Colaborativo</option>
                </select>
              </label>
            </div>

            <label>
              <span>Tipos de Registro (separados por coma):</span>
              <input
                type="text"
                placeholder="civil, parish, immigration, census"
                value={recordTypes}
                onChange={(e) => setRecordTypes(e.target.value)}
              />
            </label>

            <label>
              <span>Notas o Descripción:</span>
              <textarea
                rows={2}
                placeholder="Instrucciones sobre qué expedientes contiene este portal..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>

            {urlTemplate && (
              <div className="url-preview-box">
                <h4>🧪 Vista Previa de Búsqueda</h4>
                <div className="preview-inputs">
                  <input
                    type="text"
                    placeholder="Apellido"
                    value={testSurname}
                    onChange={(e) => setTestSurname(e.target.value)}
                  />
                  <input
                    type="text"
                    placeholder="Nombre"
                    value={testGivenName}
                    onChange={(e) => setTestGivenName(e.target.value)}
                  />
                </div>
                <p className="preview-url">
                  <strong>Enlace generado:</strong>{" "}
                  <a href={previewUrl} target="_blank" rel="noreferrer">
                    {previewUrl}
                  </a>
                </p>
              </div>
            )}

            <button type="submit" className="btn-primary">
              Guardar Fuente
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
