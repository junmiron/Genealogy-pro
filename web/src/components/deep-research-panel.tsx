import { useEffect, useState } from "react";
import {
  AiModel,
  answerAssistedSearch,
  AssistedRun,
  confirmResearchItem,
  createResearchRun,
  DeepResearchDossier,
  fetchAiStatus,
  fetchPacksSources,
  fetchResearchItems,
  investigatePerson,
  OpenRegisterSource,
  PastedResearchResults,
  pasteResearchItem,
  ResearchItem,
  ResearchLead,
  ResearchRunCreated,
  searchOpenRegisters,
  startAssistedSearch,
} from "../lib/api";
import { A2uiCard, CardAction } from "../lib/a2ui";
import { ErrorBanner } from "./error-banner";

interface DeepResearchPanelProps {
  personId?: string;
}

/** One prioritized lead, with how it may be searched and why.
 *
 * The method comes from the source's access profile on the server; the panel only shows it. A
 * lead that says `manual` is not a broken link -- it is one that has to be opened by hand. */
export function LeadCard({ lead }: { lead: ResearchLead }) {
  return (
    <div className={`lead-card priority-${lead.priority}`}>
      <div className="lead-header">
        <span className="lead-category-tag">{(lead.category || "").toUpperCase()}</span>
        <span className="lead-country-badge">{lead.country}</span>
        <span className="lead-priority-badge">Prioridad {lead.priority}</span>
      </div>
      <div className="lead-body">
        <strong>{lead.source_name}</strong>
        <p>{lead.lead_description}</p>
        <p className="lead-access">
          Acceso: <strong>{lead.access_method ?? "manual"}</strong>
          {lead.access_reason ? ` - ${lead.access_reason}` : ""}
        </p>
      </div>
      <a
        href={lead.search_url}
        target="_blank"
        rel="noreferrer"
        className="btn-open-search"
      >
        Abrir Búsqueda en Registro ↗
      </a>
    </div>
  );
}

export function DeepResearchPanel({ personId = "" }: DeepResearchPanelProps) {
  // The shell's person control owns selection; this panel reads it.
  const selectedPersonId = personId;
  const [countryFilter, setCountryFilter] = useState("");
  const [aiBackend, setAiBackend] = useState("auto");
  const [serverModels, setServerModels] = useState<AiModel[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [customModel, setCustomModel] = useState<string>("");
  const [loadingModels, setLoadingModels] = useState<boolean>(false);
  const [dossier, setDossier] = useState<DeepResearchDossier | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function refreshModels(backendToProbe?: string, force = false) {
    const target = backendToProbe || aiBackend;
    if (target === "none") {
      setServerModels([]);
      return;
    }
    setLoadingModels(true);
    try {
      const probeTarget = target === "auto" ? undefined : target;
      const status = await fetchAiStatus(probeTarget, undefined, force);
      if (status.models && status.models.length > 0) {
        setServerModels(status.models);
        const exists = status.models.some((m) => m.model_id === selectedModel);
        if (!exists && selectedModel !== "__custom__") {
          const firstLoaded = status.models.find((m) => m.loaded);
          const defaultModel = firstLoaded || status.models[0];
          setSelectedModel(defaultModel.model_id);
        }
      } else {
        setServerModels([]);
      }
    } catch (cause) {
      setServerModels([]);
      setError(
        cause instanceof Error ? cause.message : "No se pudieron detectar los modelos del servidor IA."
      );
    } finally {
      setLoadingModels(false);
    }
  }

  useEffect(() => {
    refreshModels(aiBackend);
  }, [aiBackend]);

  // Directory and quick search state
  const [sources, setSources] = useState<OpenRegisterSource[]>([]);
  const [catalogCountry, setCatalogCountry] = useState("");
  const [searchSurname, setSearchSurname] = useState("");
  const [searchGivenName, setSearchGivenName] = useState("");
  const [searchYear, setSearchYear] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<OpenRegisterSource[]>([]);

  // The run queue: one page of items, one item in hand, and what its paste produced.
  const [run, setRun] = useState<ResearchRunCreated | null>(null);
  const [queueBusy, setQueueBusy] = useState(false);
  const [workingItemId, setWorkingItemId] = useState<string | null>(null);
  const [pasteText, setPasteText] = useState("");
  const [pasteBusy, setPasteBusy] = useState(false);
  const [pasteResult, setPasteResult] = useState<PastedResearchResults | null>(null);
  const workingItem = run?.items.find((item) => item.id === workingItemId) ?? null;

  // The assisted session, if one is open: its challenge is drawn by the A2UI adapter.
  const [assisted, setAssisted] = useState<AssistedRun | null>(null);
  const [assistedBusy, setAssistedBusy] = useState(false);

  async function loadCatalog(country?: string) {
    try {
      const data = await fetchPacksSources(country);
      setSources(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudo cargar el catálogo de fuentes.");
    }
  }

  useEffect(() => {
    loadCatalog(catalogCountry);
  }, [catalogCountry]);

  function chosenModel(): string | undefined {
    return selectedModel === "__custom__"
      ? customModel.trim() || undefined
      : selectedModel.trim() || customModel.trim() || undefined;
  }

  async function handleInvestigate(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedPersonId) return;
    setLoading(true);
    setError("");
    setDossier(null);

    try {
      const data = await investigatePerson(
        selectedPersonId,
        countryFilter || undefined,
        aiBackend === "auto" ? undefined : aiBackend,
        undefined,
        chosenModel()
      );
      setDossier(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error ejecutando investigación");
    } finally {
      setLoading(false);
    }
  }

  async function handleSearchRegisters(e: React.FormEvent) {
    e.preventDefault();
    if (!searchSurname.trim() && !searchGivenName.trim()) return;
    setSearching(true);
    try {
      const data = await searchOpenRegisters({
        surname: searchSurname.trim(),
        given_name: searchGivenName.trim(),
        country: catalogCountry || undefined,
        year: searchYear ? parseInt(searchYear, 10) : undefined,
      });
      setSearchResults(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudieron buscar registros.");
    } finally {
      setSearching(false);
    }
  }

  function replaceItem(updated: ResearchItem) {
    setRun((current) =>
      current === null
        ? current
        : {
            ...current,
            items: current.items.map((item) => (item.id === updated.id ? updated : item)),
          }
    );
  }

  async function handleStartRun() {
    if (!selectedPersonId) return;
    setQueueBusy(true);
    setError("");
    setPasteResult(null);
    setWorkingItemId(null);
    try {
      const created = await createResearchRun([selectedPersonId]);
      // The queue is read a page at a time; the create response is not a licence to load a
      // whole-tree run into the panel.
      const page = await fetchResearchItems(created.run.id, { limit: 50 });
      setRun({ ...created, items: page });
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "No se pudo preparar la cola de búsquedas."
      );
    } finally {
      setQueueBusy(false);
    }
  }

  async function handleConfirm(itemId: string) {
    setError("");
    try {
      replaceItem(await confirmResearchItem(itemId));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudo confirmar la búsqueda.");
    }
  }

  async function handlePaste(e: React.FormEvent) {
    e.preventDefault();
    if (!workingItemId || !pasteText.trim()) return;
    setPasteBusy(true);
    setError("");
    setPasteResult(null);
    try {
      const result = await pasteResearchItem(workingItemId, pasteText, {
        ai_backend: aiBackend === "auto" ? undefined : aiBackend,
        model_id: chosenModel(),
      });
      setPasteResult(result);
      setRun((current) =>
        current === null
          ? current
          : {
              ...current,
              items: current.items.map((item) =>
                item.id === result.item_id
                  ? {
                      ...item,
                      state: result.state,
                      state_reason: result.warning ?? item.state_reason,
                    }
                  : item
              ),
            }
      );
      setWorkingItemId(null);
      setPasteText("");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "No se pudieron leer los resultados pegados."
      );
    } finally {
      setPasteBusy(false);
    }
  }

  function sourceOf(sourceId: string): OpenRegisterSource | null {
    return sources.find((source) => source.id === sourceId) ?? null;
  }

  function searchUrl(source: OpenRegisterSource, item: ResearchItem): string {
    const url = source.search_url_template
      .replace("{surname}", encodeURIComponent(item.surnames[0] ?? ""))
      .replace("{given_name}", "")
      .replace("{year}", item.year_from !== null ? String(item.year_from) : "");
    return url || source.base_url;
  }

  function applyAssisted(result: AssistedRun) {
    const state = result.state;
    if (state !== null) {
      const reason = result.pasted?.warning ?? result.message;
      setRun((current) =>
        current === null
          ? current
          : {
              ...current,
              items: current.items.map((item) =>
                item.id === result.item_id ? { ...item, state, state_reason: reason } : item
              ),
            }
      );
    }
    if (result.pasted) setPasteResult(result.pasted);
  }

  async function handleStartAssisted(item: ResearchItem) {
    setAssistedBusy(true);
    setError("");
    setPasteResult(null);
    try {
      const result = await startAssistedSearch(item.id);
      setAssisted(result);
      applyAssisted(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudo abrir la búsqueda asistida.");
    } finally {
      setAssistedBusy(false);
    }
  }

  async function handleCaptchaAnswer(action: CardAction) {
    if (!assisted?.session_id) return;
    const answer = String(action.context.answer ?? "").trim();
    if (!answer) return;
    setAssistedBusy(true);
    setError("");
    try {
      const result = await answerAssistedSearch(assisted.item_id, assisted.session_id, answer);
      setAssisted(result);
      applyAssisted(result);
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "No se pudo enviar la respuesta del captcha."
      );
    } finally {
      setAssistedBusy(false);
    }
  }

  return (
    <section className="deep-research-panel" aria-label="deep research agent">
      <div className="panel-header">
        <h2>🧭 Agente Investigador Profundo & Registros Abiertos por País</h2>
        <p className="panel-subtitle">
          Investigue orígenes migratorios, manifiestos de barcos (CEMLA, CISEI, Ellis Island),
          censos históricos, actas de estado civil (PARES, Antenati) y hemerotecas digitales.
        </p>
      </div>

      <ErrorBanner message={error} />

      <div className="research-agent-grid">
        {/* Investigation form */}
        <div className="agent-runner-card">
          <h3>🤖 Iniciar Investigación en Línea de Ancestro</h3>
          <form onSubmit={handleInvestigate} className="investigate-form">
            <label>
              <span>Ancestro a Investigar:</span>
              <span className="person-context-label">
                {selectedPersonId || "ninguno seleccionado"}
              </span>
            </label>

            <label>
              <span>Foco Geográfico / Corredor Migratorio:</span>
              <select
                value={countryFilter}
                onChange={(e) => setCountryFilter(e.target.value)}
              >
                <option value="">🌐 Global (Todos los países: AR, ES, IT, PL, US - Recomendado)</option>
                <option value="AR">🇦🇷 Argentina (CEMLA, AGN, Censos 1869/1895)</option>
                <option value="ES">🇪🇸 España (PARES, Registro Civil, BNE)</option>
                <option value="IT">🇮🇹 Italia (Antenati, CISEI, Stato Civile)</option>
                <option value="PL">🇵🇱 Polonia (Geneteka, Szukaj w Archiwach, BaSIA, Polona)</option>
                <option value="US">🇺🇸 Estados Unidos (Ellis Island, NARA, Census)</option>
              </select>
            </label>

            <label>
              <span>Motor de Síntesis IA:</span>
              <select
                aria-label="motor ia sintesis"
                value={aiBackend}
                onChange={(e) => setAiBackend(e.target.value)}
              >
                <option value="auto">Auto-detectar (Strata / LM Studio)</option>
                <option value="lmstudio">LM Studio (localhost:1234)</option>
                <option value="strata">Strata (127.0.0.1:47831)</option>
                <option value="none">Heurístico / Sin IA (Reglas locales)</option>
              </select>
            </label>

            {aiBackend !== "none" && (
              <div className="model-selection-box">
                <div className="model-header-row">
                  <label className="model-label">
                    <span>
                      Modelo LLM de Síntesis:
                      {loadingModels && <em className="loading-badge"> (detectando...)</em>}
                    </span>
                    {serverModels.length > 0 ? (
                      <select
                        aria-label="modelo llm seleccionado"
                        value={selectedModel}
                        onChange={(e) => setSelectedModel(e.target.value)}
                      >
                        <option value="">-- Automático / Primer modelo disponible --</option>
                        {serverModels.map((m) => (
                          <option key={m.model_id} value={m.model_id}>
                            {m.model_id} {m.vision ? "👁️ [Visión]" : "💬 [LLM]"} {m.loaded ? "✓" : ""}
                          </option>
                        ))}
                        <option value="__custom__">✏️ Escribir modelo personalizado...</option>
                      </select>
                    ) : (
                      <div className="custom-model-input-group">
                        <input
                          type="text"
                          aria-label="modelo llm manual"
                          placeholder="ej. qwen2.5-7b-instruct o llama-3.1-8b"
                          value={customModel}
                          onChange={(e) => setCustomModel(e.target.value)}
                        />
                      </div>
                    )}
                    {selectedModel === "__custom__" && serverModels.length > 0 && (
                      <input
                        type="text"
                        className="custom-model-input"
                        placeholder="ej. qwen2.5-7b-instruct"
                        value={customModel}
                        onChange={(e) => setCustomModel(e.target.value)}
                      />
                    )}
                  </label>
                  <button
                    type="button"
                    className="btn-refresh-models"
                    onClick={() => refreshModels(aiBackend, true)}
                    title="Consultar modelos cargados en el servidor local"
                    disabled={loadingModels}
                  >
                    🔄 {loadingModels ? "Sondeando..." : "Actualizar"}
                  </button>
                </div>
              </div>
            )}

            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? "Analizando y cruzando archivos..." : "🔍 Investigar Ancestro"}
            </button>
          </form>

          {/* Dossier Results */}
          {dossier && (
            <div className="dossier-result">
              <div className="dossier-header">
                <h4>Expediente de Investigación: {dossier.person_name}</h4>
              </div>

              {dossier.identified_gaps.length > 0 && (
                <div className="gaps-box">
                  <strong>Lagunas Documentales Detectadas:</strong>
                  <ul>
                    {dossier.identified_gaps.map((g) => (
                      <li key={g} className="gap-tag">
                        ⚠️ {g}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="strategy-box">
                <div className="strategy-box-header">
                  <strong>Estrategia Recomendada por el Agente:</strong>
                  {dossier.backend_used && (
                    <span className="ai-source-badge">
                      🤖 Generado con {dossier.backend_used.toUpperCase()}
                      {dossier.model_used ? ` (${dossier.model_used})` : ""}
                    </span>
                  )}
                </div>
                <p>{dossier.recommended_strategy}</p>
              </div>

              <div className="leads-list">
                <strong>Pistas Priorizadas en Registros Abiertos ({dossier.leads.length}):</strong>
                {dossier.leads.map((lead) => (
                  <LeadCard key={lead.source_id} lead={lead} />
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Multi-Country Register Directory & Search */}
        <div className="registers-catalog-card">
          <h3>🌐 Búsqueda Simultánea en Registros Abiertos</h3>
          <div className="catalog-tabs">
            {["", "AR", "ES", "IT", "PL", "US"].map((c) => (
              <button
                key={c}
                type="button"
                className={`tab-btn ${catalogCountry === c ? "active" : ""}`}
                onClick={() => setCatalogCountry(c)}
              >
                {c === ""
                  ? "🌐 Todos los Países"
                  : c === "AR"
                  ? "🇦🇷 Argentina"
                  : c === "ES"
                  ? "🇪🇸 España"
                  : c === "IT"
                  ? "🇮🇹 Italia"
                  : c === "PL"
                  ? "🇵🇱 Polonia"
                  : "🇺🇸 EE.UU."}
              </button>
            ))}
          </div>

          <form onSubmit={handleSearchRegisters} className="quick-search-form">
            <div className="form-row">
              <input
                type="text"
                placeholder="Apellido (ej. Mirón)"
                value={searchSurname}
                onChange={(e) => setSearchSurname(e.target.value)}
              />
              <input
                type="text"
                placeholder="Nombre (ej. Arnoldo)"
                value={searchGivenName}
                onChange={(e) => setSearchGivenName(e.target.value)}
              />
              <input
                type="number"
                placeholder="Año aprox."
                style={{ width: "100px" }}
                value={searchYear}
                onChange={(e) => setSearchYear(e.target.value)}
              />
              <button type="submit" className="btn-search-registers" disabled={searching}>
                Buscar
              </button>
            </div>
          </form>

          <div className="registers-directory">
            <h4>Repositorios Oficiales del Pack ({sources.length}):</h4>
            <ul className="directory-list">
              {(searchResults.length > 0 ? searchResults : sources).map((src) => (
                <li key={src.id} className="directory-item">
                  <div className="dir-item-info">
                    <strong>{src.name}</strong>
                    <span className="badge-tier">Tier {src.tier}</span>
                    <p className="dir-desc">{src.description}</p>
                  </div>
                  {src.search_url ? (
                    <a
                      href={src.search_url}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-search-lead"
                    >
                      Consultar Archivo ↗
                    </a>
                  ) : (
                    <a
                      href={src.base_url}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-visit-site"
                    >
                      Visitar Portal ↗
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* The run queue: what will be searched, what waits, and where a result is pasted */}
        <div className="agent-runner-card research-queue-card">
          <h3>📋 Cola de Búsquedas del Ancestro</h3>
          <p className="panel-subtitle">
            Una fila por búsqueda: misma fuente, mismos apellidos y mismos años se trabajan una
            sola vez.
          </p>
          <button
            type="button"
            className="btn-primary"
            onClick={handleStartRun}
            disabled={!selectedPersonId || queueBusy}
          >
            {queueBusy ? "Preparando la cola..." : "Preparar búsquedas para este ancestro"}
          </button>
          {!selectedPersonId && (
            <p className="queue-hint">Seleccione un ancestro para preparar su cola.</p>
          )}

          {run && (
            <div className="queue-box">
              <p className="queue-summary">
                {run.items.length} búsqueda(s) en la cola · {run.run.id}
              </p>
              <ul className="queue-list" aria-label="cola de búsquedas">
                {run.items.map((item) => {
                  const source = sourceOf(item.source_id);
                  const workable =
                    item.state === "pending" || item.state === "waiting_user";
                  return (
                    <li key={item.id} className={`queue-item state-${item.state}`}>
                      <div className="queue-item-head">
                        <strong>{item.source_id}</strong>
                        <span className="queue-state">{item.state}</span>
                      </div>
                      <p className="queue-terms">
                        {item.surnames.length > 0 ? item.surnames.join(" · ") : "sin apellidos"}
                        {item.year_from !== null
                          ? ` · ${item.year_from}-${item.year_to ?? ""}`
                          : ""}
                      </p>
                      {item.state_reason && <p className="queue-reason">{item.state_reason}</p>}
                      {item.state === "needs_confirmation" && (
                        <button
                          type="button"
                          className="btn-search-registers"
                          onClick={() => handleConfirm(item.id)}
                        >
                          Confirmar que puede buscarse
                        </button>
                      )}
                      {source && (
                        <a
                          className="btn-search-lead"
                          href={searchUrl(source, item)}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Abrir búsqueda ↗
                        </a>
                      )}
                      {workable && source?.access_method === "assisted" && (
                        <button
                          type="button"
                          className="btn-search-lead"
                          onClick={() => handleStartAssisted(item)}
                          disabled={assistedBusy}
                        >
                          Buscar en la app
                        </button>
                      )}
                      {workable && (
                        <button
                          type="button"
                          className="btn-search-registers"
                          onClick={() => {
                            setWorkingItemId(item.id);
                            setPasteText("");
                            setPasteResult(null);
                          }}
                        >
                          Pegar resultados
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {workingItem && (
            <form onSubmit={handlePaste} className="queue-paste-form">
              <label>
                <span>Resultados pegados para {workingItem.source_id}:</span>
                <textarea
                  aria-label="resultados pegados"
                  rows={6}
                  value={pasteText}
                  onChange={(e) => setPasteText(e.target.value)}
                  placeholder="Pegue aquí la tabla de resultados tal como la muestra el archivo..."
                />
              </label>
              <button
                type="submit"
                className="btn-primary"
                disabled={pasteBusy || !pasteText.trim()}
              >
                {pasteBusy ? "Leyendo la página..." : "Procesar resultados"}
              </button>
            </form>
          )}

          {pasteResult && (
            <div className="paste-result" role="status">
              <strong>{pasteResult.outcome}</strong> · {pasteResult.rows.length} fila(s) leída(s)
              · {pasteResult.proposal_ids.length} propuesta(s) pendiente(s)
              {pasteResult.warning && <p className="queue-warning">⚠️ {pasteResult.warning}</p>}
            </div>
          )}

          {assisted?.challenge?.image && assisted.session_id && (
            <A2uiCard
              key={assisted.session_id}
              card={{
                kind: "captcha",
                surfaceId: `captcha-${assisted.session_id}`,
                prompt: assisted.challenge.note || "Resuelva el captcha de la fuente",
                imageUrl: `data:image/png;base64,${assisted.challenge.image}`,
                fieldLabel: "Respuesta del captcha",
                submitLabel: "Enviar respuesta",
                actionName: "submit_captcha",
              }}
              onAction={handleCaptchaAnswer}
            />
          )}
          {assisted?.challenge?.kind === "widget" && (
            <p className="queue-reason">
              El captcha no es una imagen con respuesta de texto: complete la búsqueda en una
              ventana visible o pegue los resultados.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
