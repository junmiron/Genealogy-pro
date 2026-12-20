import { useState, useRef, useEffect } from "react";
import { BulkImportResult, DocumentIntakeResult, bulkImportDocuments, ingestDocument, fetchAiStatus, AiModel } from "../lib/api";
import { useLocale } from "../lib/i18n";

interface DocumentIngestPanelProps {
  personId?: string;
  personLabel?: string;
  onOpenReviewQueue?: () => void;
}

/** Record types whose rows the server reads as an arrival list. The browser uses this only to
 *  decide whether pasted text alone can be submitted -- never which rows are proposed. */
export const ARRIVAL_DOCUMENT_TYPES = new Set([
  "immigration_record",
  "immigration_manifest",
  "passenger_manifest",
]);

export function canSubmitWithoutFile(documentType: string, pastedText: string): boolean {
  return ARRIVAL_DOCUMENT_TYPES.has(documentType) && pastedText.trim().length > 0;
}

/** What the server read and left out, shown as received: the browser chooses nothing here. */
export function ArrivalSummary({
  rows,
  reasons,
  warning,
}: {
  rows: string[];
  reasons: string[];
  warning?: string | null;
}) {
  const { t } = useLocale();
  return (
    <div className="arrival-summary">
      {warning && <div className="error-banner">{warning}</div>}
      <h4>{t("ingest.arrivalRows", { count: rows.length })}</h4>
      <pre>{rows.join("\n\n")}</pre>
      <h4>{t("ingest.arrivalNotProposed")}</h4>
      <ul>
        {reasons.length === 0 ? <li>{t("ingest.arrivalAllProposed")}</li> : null}
        {reasons.map((reason, index) => (
          <li key={index}>{reason}</li>
        ))}
      </ul>
    </div>
  );
}

export function DocumentIngestPanel({
  personId = "",
  personLabel = "",
  onOpenReviewQueue,
}: DocumentIngestPanelProps) {
  const { t } = useLocale();
  const [activeMode, setActiveMode] = useState<"file_explorer" | "manual_path">(
    "file_explorer"
  );
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileBase64, setFileBase64] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [filePath, setFilePath] = useState("");
  const [docType, setDocType] = useState("birth_certificate");
  const [title, setTitle] = useState("");
  // The person comes from the shell's shared context, not a second picker.
  const subjectPersonId = personId;
  const [manualText, setManualText] = useState("");
  const [aiBackend, setAiBackend] = useState("auto");
  const [serverModels, setServerModels] = useState<AiModel[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [customModel, setCustomModel] = useState<string>("");
  const [loadingModels, setLoadingModels] = useState<boolean>(false);
  const [serverReachable, setServerReachable] = useState<boolean | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DocumentIntakeResult | null>(null);
  const [bulkFolder, setBulkFolder] = useState("");
  const [bulkMode, setBulkMode] = useState<"selected_person" | "match_existing">("selected_person");
  const [bulkLoading, setBulkLoading] = useState(false);
  const [bulkError, setBulkError] = useState("");
  const [bulkResult, setBulkResult] = useState<BulkImportResult | null>(null);

  function cleanPathString(val: string): string {
    return val.trim().replace(/^["']|["']$/g, "").trim();
  }

  async function refreshModels(backendToProbe?: string) {
    const target = backendToProbe || aiBackend;
    if (target === "none") {
      setServerModels([]);
      setServerReachable(null);
      return;
    }
    setLoadingModels(true);
    try {
      const probeTarget = target === "auto" ? undefined : target;
      const status = await fetchAiStatus(probeTarget, undefined, true);
      setServerReachable(status.available);
      if (status.models && status.models.length > 0) {
        setServerModels(status.models);
        // Pre-select vision model or loaded model if current selectedModel is not in list
        const exists = status.models.some((m) => m.model_id === selectedModel);
        if (!exists && selectedModel !== "__custom__") {
          const visionModel = status.models.find((m) => m.vision);
          const firstLoaded = status.models.find((m) => m.loaded);
          const defaultModel = visionModel || firstLoaded || status.models[0];
          setSelectedModel(defaultModel.model_id);
        }
      } else {
        setServerModels([]);
      }
    } catch {
      setServerReachable(false);
      setServerModels([]);
    } finally {
      setLoadingModels(false);
    }
  }

  useEffect(() => {
    refreshModels(aiBackend);
  }, [aiBackend]);

  function handleFileSelected(file: File | undefined) {
    if (!file) return;
    setSelectedFile(file);
    setError("");
    if (!title.trim()) {
      setTitle(file.name.replace(/\.[^/.]+$/, "").replace(/[-_]/g, " "));
    }
    const reader = new FileReader();
    reader.onload = (e) => {
      const b64 = e.target?.result as string;
      setFileBase64(b64 || "");
    };
    reader.onerror = () => {
      setError(t("ingest.readFileError"));
    };
    reader.readAsDataURL(file);
  }

  function handleClearFile() {
    setSelectedFile(null);
    setFileBase64("");
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      handleFileSelected(file);
    }
  }

  function handleDragOver(e: React.DragEvent) {
    e.preventDefault();
    setIsDragging(true);
  }

  function handleDragLeave(e: React.DragEvent) {
    e.preventDefault();
    setIsDragging(false);
  }

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault();

    const cleanedPath = cleanPathString(filePath);
    const hasFile =
      activeMode === "file_explorer"
        ? Boolean(selectedFile && fileBase64)
        : Boolean(cleanedPath);
    // An arrival record may be pasted text alone: a copied results table needs no file.
    const pastedOnly = canSubmitWithoutFile(docType, manualText);
    if (!hasFile && !pastedOnly) {
      setError(
        activeMode === "file_explorer"
          ? t("ingest.pickFile")
          : t("ingest.pickPath")
      );
      return;
    }

    setLoading(true);
    setError("");
    setResult(null);

    const effectiveModel =
      selectedModel === "__custom__"
        ? customModel.trim() || undefined
        : (selectedModel.trim() || customModel.trim() || undefined);

    try {
      const common = {
        document_type: docType,
        subject_person_id: subjectPersonId || undefined,
        title: title.trim() || undefined,
        raw_text: manualText.trim() || undefined,
        ai_backend: aiBackend === "auto" ? undefined : aiBackend,
        model_id: effectiveModel,
      };
      const payload =
        activeMode === "file_explorer" && selectedFile && fileBase64
          ? {
              file_content_base64: fileBase64,
              file_name: selectedFile.name || "documento_adjunto.jpg",
              ...common,
            }
          : activeMode === "manual_path" && cleanedPath
          ? { file_path: cleanedPath, ...common }
          : common;

      const res = await ingestDocument(payload);
      setResult(res);
      handleClearFile();
      setFilePath("");
      setTitle("");
      setManualText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("ingest.ingestError"));
    } finally {
      setLoading(false);
    }
  }

  const isImage =
    Boolean(selectedFile && (
      selectedFile.type.startsWith("image/") ||
      /\.(jpe?g|png|webp|gif|bmp|tiff?)$/i.test(selectedFile.name)
    ));

  return (
    <section className="document-ingest-panel" aria-label={t("ingest.aria")}>
      <div className="panel-header">
        <h2>{t("ingest.title")}</h2>
        <p className="panel-subtitle">{t("ingest.subtitle")}</p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="ingest-grid">
        <form onSubmit={handleIngest} className="ingest-form">
          {/* Mode Selector Tabs */}
          <div className="ingest-mode-tabs" role="tablist" aria-label={t("ingest.modeAria")}>
            <button
              type="button"
              role="tab"
              aria-selected={activeMode === "file_explorer"}
              className={`mode-tab-btn ${activeMode === "file_explorer" ? "active" : ""}`}
              onClick={() => setActiveMode("file_explorer")}
            >
              {t("ingest.modeExplorer")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeMode === "manual_path"}
              className={`mode-tab-btn ${activeMode === "manual_path" ? "active" : ""}`}
              onClick={() => setActiveMode("manual_path")}
            >
              {t("ingest.modePath")}
            </button>
          </div>

          {activeMode === "file_explorer" ? (
            <div
              className={`ingest-dropzone ${isDragging ? "dragging" : ""}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <input
                ref={fileInputRef}
                type="file"
                id="doc-file-input"
                className="visually-hidden-file-input"
                accept="image/*,.pdf,.txt,.md,.json,.csv"
                onChange={(e) => handleFileSelected(e.target.files?.[0])}
              />

              {!selectedFile ? (
                <div className="dropzone-empty">
                  <div className="dropzone-icon">↑</div>
                  <p className="dropzone-main-text">
                    {t("ingest.dropMain")}
                  </p>
                  <p className="dropzone-sub-text">
                    {t("ingest.dropSub")}
                  </p>
                  <button
                    type="button"
                    className="btn-browse-file"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    {t("ingest.browse")}
                  </button>
                </div>
              ) : (
                <div className="file-selected-card">
                  {isImage && fileBase64 && (
                    <div className="thumbnail-container">
                      <img
                        src={fileBase64}
                        alt={t("ingest.previewAlt")}
                        className="doc-preview-thumbnail"
                      />
                    </div>
                  )}
                  <div className="file-info-details">
                    <span className="file-selected-name"> {selectedFile.name}</span>
                    <span className="file-selected-size">
                      {(selectedFile.size / 1024 > 1024
                        ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB`
                        : `${(selectedFile.size / 1024).toFixed(1)} KB`)}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn-remove-selected-file"
                    onClick={handleClearFile}
                    title={t("ingest.removeTitle")}
                  >
                    {t("ingest.remove")}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <label>
              <span>{t("ingest.pathLabel")}</span>
              <input
                type="text"
                placeholder={t("ingest.pathPlaceholder")}
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
              />
              <span className="input-tip">{t("ingest.pathTip")}</span>
            </label>
          )}

          <div className="form-row">
            <label>
              <span>{t("ingest.docType")}</span>
              <select value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="birth_certificate">{t("ingest.docType.birth")}</option>
                <option value="marriage_certificate">{t("ingest.docType.marriage")}</option>
                <option value="death_certificate">{t("ingest.docType.death")}</option>
                <option value="immigration_manifest">{t("ingest.docType.manifest")}</option>
                <option value="immigration_record">{t("ingest.docType.immigration")}</option>
                <option value="letter">{t("ingest.docType.letter")}</option>
                <option value="note">{t("ingest.docType.note")}</option>
                <option value="photo">{t("ingest.docType.photo")}</option>
              </select>
            </label>

            <label>
              <span>{t("ingest.linkPerson")}</span>
              <span className="person-context-label">
                {personLabel || subjectPersonId || t("ingest.unlinked")}
              </span>
            </label>

            <label>
              <span>{t("ingest.backend")}</span>
              <select
                aria-label={t("ingest.backendAria")}
                value={aiBackend}
                onChange={(e) => setAiBackend(e.target.value)}
              >
                <option value="auto">{t("ingest.backend.auto")}</option>
                <option value="lmstudio">LM Studio (localhost:1234)</option>
                <option value="strata">Strata (127.0.0.1:47831)</option>
                <option value="none">{t("ingest.backend.none")}</option>
              </select>
            </label>
          </div>

          {/* Model Selection Row for LM Studio and Strata */}
          {aiBackend !== "none" && (
            <div className="model-selection-box">
              <div className="model-header-row">
                <label className="model-label">
                  <span>
                    {t("ingest.modelLabel")}
                    {loadingModels && <em className="loading-badge"> {t("ingest.detecting")}</em>}
                  </span>
                  {serverModels.length > 0 ? (
                    <select
                      aria-label={t("ingest.modelAria")}
                      value={selectedModel}
                      onChange={(e) => setSelectedModel(e.target.value)}
                    >
                      <option value="">{t("ingest.modelAuto")}</option>
                      {serverModels.map((m) => (
                        <option key={m.model_id} value={m.model_id}>
                          {m.model_id} {m.vision ? t("ingest.modelVisionTag") : t("deepResearch.llmTag")} {m.loaded ? "" : ""}
                        </option>
                      ))}
                      <option value="__custom__">{t("ingest.modelCustomOption")}</option>
                    </select>
                  ) : (
                    <div className="custom-model-input-group">
                      <input
                        type="text"
                        aria-label={t("ingest.modelManualAria")}
                        placeholder={t("ingest.modelPlaceholder")}
                        value={customModel}
                        onChange={(e) => setCustomModel(e.target.value)}
                      />
                    </div>
                  )}
                  {selectedModel === "__custom__" && serverModels.length > 0 && (
                    <input
                      type="text"
                      className="custom-model-input"
                      placeholder={t("ingest.modelPlaceholderShort")}
                      value={customModel}
                      onChange={(e) => setCustomModel(e.target.value)}
                    />
                  )}
                </label>
                <button
                  type="button"
                  className="btn-refresh-models"
                  onClick={() => refreshModels()}
                  title={t("ingest.refreshModelsTitle")}
                  disabled={loadingModels}
                >
                   {loadingModels ? t("ai.probing") : t("ingest.refresh")}
                </button>
              </div>
              <span className="input-tip">
                {serverModels.length > 0
                  ? t("ingest.modelTip.loaded")
                  : serverReachable === false
                  ? t("ingest.modelTip.unreachable")
                  : t("ingest.modelTip.none")}
              </span>
            </div>
          )}

          <label>
            <span>{t("ingest.citationLabel")}</span>
            <input
              type="text"
              placeholder={t("ingest.citationPlaceholder")}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>

          <label>
            <span>{t("ingest.manualLabel")}</span>
            <textarea
              rows={3}
              placeholder={t("ingest.manualPlaceholder")}
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
            />
            {ARRIVAL_DOCUMENT_TYPES.has(docType) && (
              <span className="input-tip">{t("ingest.arrivalTip")}</span>
            )}
          </label>

          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? t("ingest.submitting") : t("ingest.submit")}
          </button>
        </form>

        {result && (
          <div className="ingest-result-card">
            <div className="result-header">
              <span className="badge-success">{t("ingest.resultSuccess")}</span>
              <span className="media-id-tag">{result.media_id}</span>
            </div>

            <div className="result-meta">
              <p>
                <strong>{t("ingest.mediaLibrary")}</strong> <code>{result.file_path}</code>
              </p>
              {result.ai_backend && (
                <p>
                  <strong>{t("ingest.processedBy")}</strong> {result.ai_backend.toUpperCase()}
                  {result.model_id ? ` (${result.model_id})` : ""}
                </p>
              )}
              <p>
                <strong>{t("ingest.segments")}</strong>{" "}
                {t("ingest.lines", { count: result.segments_count })}
              </p>
              <p>
                <strong>{t("ingest.proposals")}</strong> {result.proposals_created}
              </p>
            </div>

            {(result.arrival_rows?.length ?? 0) > 0 || (result.arrival_reasons?.length ?? 0) > 0 ? (
              <ArrivalSummary
                rows={result.arrival_rows ?? []}
                reasons={result.arrival_reasons ?? []}
                warning={result.arrival_warning}
              />
            ) : null}

            <div className="transcript-preview">
              <h4>{t("ingest.transcription")}</h4>
              <pre>{result.transcription}</pre>
            </div>

            {onOpenReviewQueue && result.proposals_created > 0 && (
              <button
                type="button"
                className="btn-review-jump"
                onClick={onOpenReviewQueue}
              >
                {t("ingest.reviewJump", { count: result.proposals_created })}
              </button>
            )}
          </div>
        )}
      </div>

      <div className="ingest-grid" style={{ marginTop: "1rem" }}>
        <form
          className="ingest-form"
          onSubmit={async (e) => {
            e.preventDefault();
            setBulkLoading(true);
            setBulkError("");
            setBulkResult(null);
            try {
              const res = await bulkImportDocuments({
                folder_path: bulkFolder.trim(),
                mode: bulkMode,
                subject_person_id: bulkMode === "selected_person" ? subjectPersonId || undefined : undefined,
                ai_backend: aiBackend === "auto" ? undefined : aiBackend,
                model_id: selectedModel === "__custom__" ? customModel.trim() || undefined : selectedModel.trim() || undefined,
              });
              setBulkResult(res);
            } catch (err) {
              setBulkError(err instanceof Error ? err.message : t("ingest.bulkError"));
            } finally {
              setBulkLoading(false);
            }
          }}
        >
          <h3>{t("ingest.bulkTitle")}</h3>
          <p className="panel-subtitle">{t("ingest.bulkSubtitle")}</p>
          {bulkError && <div className="error-banner">{bulkError}</div>}
          <label>
            <span>{t("ingest.bulkFolder")}</span>
            <input type="text" value={bulkFolder} onChange={(e) => setBulkFolder(e.target.value)} placeholder={t("ingest.bulkFolderPlaceholder")} />
          </label>
          <div className="form-row">
            <label>
              <span>{t("ingest.bulkMode")}</span>
              <select value={bulkMode} onChange={(e) => setBulkMode(e.target.value as "selected_person" | "match_existing")}>
                <option value="selected_person">{t("ingest.bulkModeA")}</option>
                <option value="match_existing">{t("ingest.bulkModeB")}</option>
              </select>
            </label>
          </div>
          <button type="submit" className="btn-primary" disabled={bulkLoading || !bulkFolder.trim() || (bulkMode === "selected_person" && !subjectPersonId)}>
            {bulkLoading ? t("ingest.bulkImporting") : t("ingest.bulkImport")}
          </button>
        </form>

        {bulkResult && (
          <div className="ingest-result-card">
            <div className="result-header">
              <span className="badge-success">{t("ingest.bulkDone")}</span>
              <span className="media-id-tag">{bulkResult.run_id}</span>
            </div>
            <div className="result-meta">
              <p><strong>{t("ingest.bulkDiscovered")}</strong> {bulkResult.files_discovered}</p>
              <p><strong>{t("ingest.bulkProcessed")}</strong> {bulkResult.files_processed}</p>
              <p><strong>{t("ingest.bulkProposals")}</strong> {bulkResult.proposals_created}</p>
              <p><strong>{t("ingest.bulkUnmatched")}</strong> {bulkResult.unmatched}</p>
              <p><strong>{t("ingest.bulkDuplicates")}</strong> {bulkResult.duplicates_skipped}</p>
              <p><strong>{t("ingest.bulkFailed")}</strong> {bulkResult.failed}</p>
            </div>
            <div className="transcript-preview">
              <h4>{t("ingest.bulkDetail")}</h4>
              <pre>{JSON.stringify(bulkResult.details, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
