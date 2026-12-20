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
import { useLocale } from "../lib/i18n";
import { ErrorBanner } from "./error-banner";

interface DeepResearchPanelProps {
  personId?: string;
  personLabel?: string;
}

/** One prioritized lead, with how it may be searched and why.
 *
 * The method comes from the source's access profile on the server; the panel only shows it. A
 * lead that says `manual` is not a broken link -- it is one that has to be opened by hand. */
export function LeadCard({ lead }: { lead: ResearchLead }) {
  const { t } = useLocale();
  return (
    <div className={`lead-card priority-${lead.priority}`}>
      <div className="lead-header">
        <span className="lead-category-tag">{(lead.category || "").toUpperCase()}</span>
        <span className="lead-country-badge">{lead.country}</span>
        <span className="lead-priority-badge">{t("deepResearch.leadPriority", { priority: lead.priority })}</span>
      </div>
      <div className="lead-body">
        <strong>{lead.source_name}</strong>
        <p>{lead.lead_description}</p>
        <p className="lead-access"> {t("deepResearch.leadAccess")} <strong>{lead.access_method ?? t("deepResearch.manual")}</strong>
          {lead.access_reason ? ` - ${lead.access_reason}` : ""}
        </p>
      </div>
      <a
        href={lead.search_url}
        target="_blank"
        rel="noreferrer"
        className="btn-open-search"
      > {t("deepResearch.leadOpen")}
      </a>
    </div>
  );
}

export function DeepResearchPanel({ personId = "", personLabel = "" }: DeepResearchPanelProps) {
  const { t } = useLocale();
  // The shell's person control owns selection; this panel reads it.
  const selectedPersonId = personId;
  const selectedPersonName = personLabel || selectedPersonId;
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
        cause instanceof Error ? cause.message : t("deepResearch.error.models")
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
      setError(cause instanceof Error ? cause.message : t("deepResearch.error.catalog"));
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
      setError(err instanceof Error ? err.message : t("deepResearch.error.investigate"));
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
      setError(cause instanceof Error ? cause.message : t("deepResearch.error.search"));
    } finally {
      setSearching(false);
    }
  }

  function replaceItem(updated: ResearchItem) {
    setRun((current) => current === null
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
        cause instanceof Error ? cause.message : t("deepResearch.error.queue")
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
      setError(cause instanceof Error ? cause.message : t("deepResearch.error.confirm"));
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
      setRun((current) => current === null
          ? current
          : {
              ...current,
              items: current.items.map((item) => item.id === result.item_id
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
        cause instanceof Error ? cause.message : t("deepResearch.error.paste")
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
      setRun((current) => current === null
          ? current
          : {
              ...current,
              items: current.items.map((item) => item.id === result.item_id ? { ...item, state, state_reason: reason } : item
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
      setError(cause instanceof Error ? cause.message : t("deepResearch.error.assisted"));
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
        cause instanceof Error ? cause.message : t("deepResearch.error.captcha")
      );
    } finally {
      setAssistedBusy(false);
    }
  }

  return (
    <section className="deep-research-panel" aria-label={t("deepResearch.aria")}>
      <div className="panel-header">
        <h2>{t("deepResearch.title")}</h2>
        <p className="panel-subtitle">{t("deepResearch.subtitle")}</p>
      </div>

      <ErrorBanner message={error} />

      <div className="research-agent-grid">
        {/* Investigation form */}
        <div className="agent-runner-card">
          <h3>{t("deepResearch.startTitle")}</h3>
          <form onSubmit={handleInvestigate} className="investigate-form">
            <label>
              <span>{t("deepResearch.ancestorLabel")}</span>
              <span className="person-context-label">
                {selectedPersonName || t("deepResearch.noneSelected")}
              </span>
            </label>

            <label>
              <span>{t("deepResearch.geoFocus")}</span>
              <select
                value={countryFilter}
                onChange={(e) => setCountryFilter(e.target.value)}
              >
                <option value="">{t("deepResearch.country.global")}</option>
                <option value="AR">{t("deepResearch.country.ar")}</option>
                <option value="ES">{t("deepResearch.country.es")}</option>
                <option value="IT">{t("deepResearch.country.it")}</option>
                <option value="PL">{t("deepResearch.country.pl")}</option>
                <option value="US">{t("deepResearch.country.us")}</option>
              </select>
            </label>

            <label>
              <span>{t("deepResearch.backendLabel")}</span>
              <select
                aria-label={t("deepResearch.backendAria")}
                value={aiBackend}
                onChange={(e) => setAiBackend(e.target.value)}
              >
                <option value="auto">{t("deepResearch.backend.auto")}</option>
                <option value="lmstudio">LM Studio (localhost:1234)</option>
                <option value="strata">Strata (127.0.0.1:47831)</option>
                <option value="none">{t("deepResearch.backend.heuristic")}</option>
              </select>
            </label>

            {aiBackend !== "none" && (
              <div className="model-selection-box">
                <div className="model-header-row">
                  <label className="model-label">
                    <span>{t("deepResearch.modelLabel")}
                      {loadingModels && <em className="loading-badge"> {t("deepResearch.detecting")}</em>}
                    </span>
                    {serverModels.length > 0 ? (
                      <select
                        aria-label={t("deepResearch.modelAria")}
                        value={selectedModel}
                        onChange={(e) => setSelectedModel(e.target.value)}
                      >
                        <option value="">{t("deepResearch.modelAuto")}</option>
                        {serverModels.map((m) => (
                          <option key={m.model_id} value={m.model_id}>
                            {m.model_id} {m.vision ? t("deepResearch.visionTag") : t("deepResearch.llmTag")} {m.loaded ? "" : ""}
                          </option>
                        ))}
                        <option value="__custom__">{t("deepResearch.modelCustom")}</option>
                      </select>
                    ) : (
                      <div className="custom-model-input-group">
                        <input
                          type="text"
                          aria-label={t("deepResearch.modelManualAria")}
                          placeholder={t("deepResearch.modelPlaceholder")}
                          value={customModel}
                          onChange={(e) => setCustomModel(e.target.value)}
                        />
                      </div>
                    )}
                    {selectedModel === "__custom__" && serverModels.length > 0 && (
                      <input
                        type="text"
                        className="custom-model-input"
                        placeholder={t("deepResearch.modelPlaceholderShort")}
                        value={customModel}
                        onChange={(e) => setCustomModel(e.target.value)}
                      />
                    )}
                  </label>
                  <button
                    type="button"
                    className="btn-refresh-models"
                    onClick={() => refreshModels(aiBackend, true)}
                    title={t("deepResearch.refreshTitle")}
                    disabled={loadingModels}
                  >
                     {loadingModels ? t("deepResearch.probing") : t("deepResearch.refresh")}
                  </button>
                </div>
              </div>
            )}

            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? t("deepResearch.analyzing") : t("deepResearch.investigate")}
            </button>
          </form>

          {/* Dossier Results */}
          {dossier && (
            <div className="dossier-result">
              <div className="dossier-header">
                <h4>{t("deepResearch.dossierTitle", { name: dossier.person_name })}</h4>
              </div>

              {dossier.identified_gaps.length > 0 && (
                <div className="gaps-box">
                  <strong>{t("deepResearch.gapsDetected")}</strong>
                  <ul>
                    {dossier.identified_gaps.map((g) => (
                      <li key={g} className="gap-tag">
                         {g}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="strategy-box">
                <div className="strategy-box-header">
                  <strong>{t("deepResearch.strategy")}</strong>
                  {dossier.backend_used && (
                    <span className="ai-source-badge">{t("deepResearch.generatedWith", { backend: dossier.backend_used.toUpperCase() })}
                      {dossier.model_used ? ` (${dossier.model_used})` : ""}
                    </span>
                  )}
                </div>
                <p>{dossier.recommended_strategy}</p>
              </div>

              <div className="leads-list">
                <strong>{t("deepResearch.leadsTitle", { count: dossier.leads.length })}</strong>
                {dossier.leads.map((lead) => (
                  <LeadCard key={lead.source_id} lead={lead} />
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Multi-Country Register Directory & Search */}
        <div className="registers-catalog-card">
          <h3>{t("deepResearch.searchTitle")}</h3>
          <div className="catalog-tabs">
            {["", "AR", "ES", "IT", "PL", "US"].map((c) => (
              <button
                key={c}
                type="button"
                className={`tab-btn ${catalogCountry === c ? "active" : ""}`}
                onClick={() => setCatalogCountry(c)}
              >
                {c === ""
                  ? t("deepResearch.allCountries")
                  : c === "AR"
                  ? t("header.pack.ar.label")
                  : c === "ES"
                  ? t("header.pack.es.label")
                  : c === "IT"
                  ? t("header.pack.it.label")
                  : c === "PL"
                  ? t("header.pack.pl.label")
                  : t("header.pack.us.label")}
              </button>
            ))}
          </div>

          <form onSubmit={handleSearchRegisters} className="quick-search-form">
            <div className="form-row">
              <input
                type="text"
                placeholder={t("deepResearch.surnamePlaceholder")}
                value={searchSurname}
                onChange={(e) => setSearchSurname(e.target.value)}
              />
              <input
                type="text"
                placeholder={t("deepResearch.givenPlaceholder")}
                value={searchGivenName}
                onChange={(e) => setSearchGivenName(e.target.value)}
              />
              <input
                type="number"
                placeholder={t("deepResearch.yearPlaceholder")}
                style={{ width: "100px" }}
                value={searchYear}
                onChange={(e) => setSearchYear(e.target.value)}
              />
              <button type="submit" className="btn-search-registers" disabled={searching}> {t("deepResearch.search")}
              </button>
            </div>
          </form>

          <div className="registers-directory">
            <h4>{t("deepResearch.repositories", { count: sources.length })}</h4>
            <ul className="directory-list">
              {(searchResults.length > 0 ? searchResults : sources).map((src) => (
                <li key={src.id} className="directory-item">
                  <div className="dir-item-info">
                    <strong>{src.name}</strong>
                    <span className="badge-tier">{t("deepResearch.tier", { tier: src.tier })}</span>
                    <p className="dir-desc">{src.description}</p>
                  </div>
                  {src.search_url ? (
                    <a
                      href={src.search_url}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-search-lead"
                    > {t("deepResearch.consultArchive")}
                    </a>
                  ) : (
                    <a
                      href={src.base_url}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-visit-site"
                    > {t("deepResearch.visitPortal")}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* The run queue: what will be searched, what waits, and where a result is pasted */}
        <div className="agent-runner-card research-queue-card">
          <h3>{t("deepResearch.queueTitle")}</h3>
          <p className="panel-subtitle">{t("deepResearch.queueSubtitle")}</p>
          <button
            type="button"
            className="btn-primary"
            onClick={handleStartRun}
            disabled={!selectedPersonId || queueBusy}
          >
            {queueBusy ? t("deepResearch.queuePreparing") : t("deepResearch.queuePrepare")}
          </button>
          {!selectedPersonId && (
            <p className="queue-hint">{t("deepResearch.queueSelectHint")}</p>
          )}

          {run && (
            <div className="queue-box">
              <p className="queue-summary">
                {t("deepResearch.queueSummary", { count: run.items.length, runId: run.run.id })}
              </p>
              <ul className="queue-list" aria-label={t("deepResearch.queueAria")}>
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
                        {item.surnames.length > 0 ? item.surnames.join(" · ") : t("deepResearch.noSurnames")}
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
                        > {t("deepResearch.confirmSearchable")}
                        </button>
                      )}
                      {source && (
                        <a
                          className="btn-search-lead"
                          href={searchUrl(source, item)}
                          target="_blank"
                          rel="noreferrer"
                        > {t("deepResearch.openSearch")}
                        </a>
                      )}
                      {workable && source?.access_method === "assisted" && (
                        <button
                          type="button"
                          className="btn-search-lead"
                          onClick={() => handleStartAssisted(item)}
                          disabled={assistedBusy}
                        > {t("deepResearch.searchInApp")}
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
                        > {t("deepResearch.pasteResults")}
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
                <span>{t("deepResearch.pasteFor", { source: workingItem.source_id })}</span>
                <textarea
                  aria-label={t("deepResearch.pasteAria")}
                  rows={6}
                  value={pasteText}
                  onChange={(e) => setPasteText(e.target.value)}
                  placeholder={t("deepResearch.pastePlaceholder")}
                />
              </label>
              <button
                type="submit"
                className="btn-primary"
                disabled={pasteBusy || !pasteText.trim()}
              >
                {pasteBusy ? t("deepResearch.pasteReading") : t("deepResearch.processResults")}
              </button>
            </form>
          )}

          {pasteResult && (
            <div className="paste-result" role="status">
              {t("deepResearch.pasteOutcome", {
                outcome: pasteResult.outcome,
                rows: pasteResult.rows.length,
                proposals: pasteResult.proposal_ids.length,
              })}
              {pasteResult.warning && <p className="queue-warning"> {pasteResult.warning}</p>}
            </div>
          )}

          {assisted?.challenge?.image && assisted.session_id && (
            <A2uiCard
              key={assisted.session_id}
              card={{
                kind: "captcha",
                surfaceId: `captcha-${assisted.session_id}`,
                prompt: assisted.challenge.note || t("deepResearch.captchaPrompt"),
                imageUrl: `data:image/png;base64,${assisted.challenge.image}`,
                fieldLabel: t("deepResearch.captchaLabel"),
                submitLabel: t("deepResearch.captchaSubmit"),
                actionName: "submit_captcha",
              }}
              onAction={handleCaptchaAnswer}
            />
          )}
          {assisted?.challenge?.kind === "widget" && (
            <p className="queue-reason">{t("deepResearch.captchaWidget")}</p>
          )}
        </div>
      </div>
    </section>
  );
}
