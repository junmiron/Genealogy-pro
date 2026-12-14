import { useState, useRef, useEffect } from "react";
import { BulkImportResult, DocumentIntakeResult, bulkImportDocuments, ingestDocument, fetchAiStatus, AiModel } from "../lib/api";

interface DocumentIngestPanelProps {
  knownPeople?: { id: string; label: string }[];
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
  return (
    <div className="arrival-summary">
      {warning && <div className="error-banner">{warning}</div>}
      <h4>Filas leídas ({rows.length}):</h4>
      <pre>{rows.join("\n\n")}</pre>
      <h4>No propuesto:</h4>
      <ul>
        {reasons.length === 0 ? <li>todas las filas se propusieron</li> : null}
        {reasons.map((reason, index) => (
          <li key={index}>{reason}</li>
        ))}
      </ul>
    </div>
  );
}

export function DocumentIngestPanel({
  knownPeople = [],
  onOpenReviewQueue,
}: DocumentIngestPanelProps) {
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
  const [subjectPersonId, setSubjectPersonId] = useState("");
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
      setError("No se pudo leer el archivo seleccionado.");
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
          ? "Por favor seleccione un archivo usando el explorador de archivos."
          : "Por favor indique la ruta del archivo local o use el explorador de archivos."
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
      setError(err instanceof Error ? err.message : "Error procesando archivo local con IA");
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
    <section className="document-ingest-panel" aria-label="local document intake">
      <div className="panel-header">
        <h2>📥 Ingesta de Archivos Locales & Transcripción VLM</h2>
        <p className="panel-subtitle">
          Incorpore partidas de nacimiento, defunción, cartas manuscritas, notas y fotografías.
          El modelo de visión local (VLM) de LM Studio o Strata transcribe el documento y propone automáticamente hechos para el árbol.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="ingest-grid">
        <form onSubmit={handleIngest} className="ingest-form">
          {/* Mode Selector Tabs */}
          <div className="ingest-mode-tabs" role="tablist" aria-label="Modo de selección de archivo">
            <button
              type="button"
              role="tab"
              aria-selected={activeMode === "file_explorer"}
              className={`mode-tab-btn ${activeMode === "file_explorer" ? "active" : ""}`}
              onClick={() => setActiveMode("file_explorer")}
            >
              📂 Explorador de Archivos (Recomendado)
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeMode === "manual_path"}
              className={`mode-tab-btn ${activeMode === "manual_path" ? "active" : ""}`}
              onClick={() => setActiveMode("manual_path")}
            >
              💻 Ruta Local en Disco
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
                  <div className="dropzone-icon">📁</div>
                  <p className="dropzone-main-text">
                    Arrastre su documento aquí o pulse para abrir el explorador
                  </p>
                  <p className="dropzone-sub-text">
                    Soporta imágenes (JPG, PNG, WebP), PDFs, actas escaneadas o notas de texto
                  </p>
                  <button
                    type="button"
                    className="btn-browse-file"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    Examinar archivos en tu equipo...
                  </button>
                </div>
              ) : (
                <div className="file-selected-card">
                  {isImage && fileBase64 && (
                    <div className="thumbnail-container">
                      <img
                        src={fileBase64}
                        alt="Vista previa del documento"
                        className="doc-preview-thumbnail"
                      />
                    </div>
                  )}
                  <div className="file-info-details">
                    <span className="file-selected-name">📄 {selectedFile.name}</span>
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
                    title="Quitar archivo seleccionado"
                  >
                    ✕ Quitar
                  </button>
                </div>
              )}
            </div>
          ) : (
            <label>
              <span>Ruta del Archivo Local (Imagen, PDF o Texto):</span>
              <input
                type="text"
                placeholder='ej. C:\Users\Nombre\Documentos\partida.jpg'
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
              />
              <span className="input-tip">
                Tip: Puede pegar la ruta copiada desde el Explorador de Windows; las comillas se limpiarán automáticamente.
              </span>
            </label>
          )}

          <div className="form-row">
            <label>
              <span>Tipo de Documento:</span>
              <select value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="birth_certificate">Partida de Nacimiento / Bautismo</option>
                <option value="marriage_certificate">Acta de Matrimonio</option>
                <option value="death_certificate">Partida de Defunción / Entierro</option>
                <option value="immigration_manifest">Manifiesto de Inmigración / Pasaporte</option>
                <option value="immigration_record">Registro de Arribo / Inmigración (CEMLA)</option>
                <option value="letter">Carta Familiar Manuscrita</option>
                <option value="note">Nota de Investigación / Testamento</option>
                <option value="photo">Fotografía de Retrato</option>
              </select>
            </label>

            <label>
              <span>Vincular a Persona del Árbol (Opcional):</span>
              <select
                value={subjectPersonId}
                onChange={(e) => setSubjectPersonId(e.target.value)}
              >
                <option value="">-- Sin vincular a priori --</option>
                {knownPeople.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>

            <label>
              <span>Motor VLM / IA Local:</span>
              <select
                aria-label="motor vlm local"
                value={aiBackend}
                onChange={(e) => setAiBackend(e.target.value)}
              >
                <option value="auto">Auto-detectar (Strata / LM Studio)</option>
                <option value="lmstudio">LM Studio (localhost:1234)</option>
                <option value="strata">Strata (127.0.0.1:47831)</option>
                <option value="none">Heurístico / Sin IA (Reglas locales)</option>
              </select>
            </label>
          </div>

          {/* Model Selection Row for LM Studio and Strata */}
          {aiBackend !== "none" && (
            <div className="model-selection-box">
              <div className="model-header-row">
                <label className="model-label">
                  <span>
                    Modelo de Visión (VLM) / Inferencia:
                    {loadingModels && <em className="loading-badge"> (detectando...)</em>}
                  </span>
                  {serverModels.length > 0 ? (
                    <select
                      aria-label="modelo ia seleccionado"
                      value={selectedModel}
                      onChange={(e) => setSelectedModel(e.target.value)}
                    >
                      <option value="">-- Automático / Primer modelo disponible --</option>
                      {serverModels.map((m) => (
                        <option key={m.model_id} value={m.model_id}>
                          {m.model_id} {m.vision ? "👁️ [Visión VLM]" : "💬 [LLM]"} {m.loaded ? "✓" : ""}
                        </option>
                      ))}
                      <option value="__custom__">✏️ Escribir modelo personalizado...</option>
                    </select>
                  ) : (
                    <div className="custom-model-input-group">
                      <input
                        type="text"
                        aria-label="modelo ia manual"
                        placeholder="ej. qwen2.5-vl-7b-instruct o llama-3.2-11b-vision"
                        value={customModel}
                        onChange={(e) => setCustomModel(e.target.value)}
                      />
                    </div>
                  )}
                  {selectedModel === "__custom__" && serverModels.length > 0 && (
                    <input
                      type="text"
                      className="custom-model-input"
                      placeholder="ej. qwen2.5-vl-7b-instruct"
                      value={customModel}
                      onChange={(e) => setCustomModel(e.target.value)}
                    />
                  )}
                </label>
                <button
                  type="button"
                  className="btn-refresh-models"
                  onClick={() => refreshModels()}
                  title="Consultar modelos cargados en el servidor local"
                  disabled={loadingModels}
                >
                  🔄 {loadingModels ? "Sondeando..." : "Actualizar"}
                </button>
              </div>
              <span className="input-tip">
                {serverModels.length > 0
                  ? "Seleccione el modelo cargado en su servidor local para evitar fallos por modelo no encontrado."
                  : serverReachable === false
                  ? "No se pudo conectar al servidor local en su puerto predeterminado. Puede especificar el modelo manualmente."
                  : "No se detectaron modelos cargados. Ingrese el ID del modelo manualmente si está activo en el servidor."}
              </span>
            </div>
          )}

          <label>
            <span>Título o Cita Documental:</span>
            <input
              type="text"
              placeholder="ej. Acta de Defunción Registro Civil Resistencia Tomo 4 Folio 12"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>

          <label>
            <span>Transcripción Manual, Texto Pegado o Pistas Paleográficas (Opcional):</span>
            <textarea
              rows={3}
              placeholder="Deje vacío para que el modelo VLM local transcriba la imagen automáticamente..."
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
            />
            {ARRIVAL_DOCUMENT_TYPES.has(docType) && (
              <span className="input-tip">
                Para tablas de resultados (CEMLA y similares), pegue el texto copiado desde el
                encabezado de la página hacia abajo -- no suba una captura: la captura puede
                perder las columnas que quedan a la derecha.
              </span>
            )}
          </label>

          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? "Transcribiendo y Extrayendo con VLM..." : "Procesar Documento con VLM"}
          </button>
        </form>

        {result && (
          <div className="ingest-result-card">
            <div className="result-header">
              <span className="badge-success">✓ Archivo Ingerido con Éxito</span>
              <span className="media-id-tag">{result.media_id}</span>
            </div>

            <div className="result-meta">
              <p>
                <strong>Biblioteca de Medios:</strong> <code>{result.file_path}</code>
              </p>
              {result.ai_backend && (
                <p>
                  <strong>Procesado por:</strong> {result.ai_backend.toUpperCase()}
                  {result.model_id ? ` (${result.model_id})` : ""}
                </p>
              )}
              <p>
                <strong>Segmentos Transcritos:</strong> {result.segments_count} líneas
              </p>
              <p>
                <strong>Propuestas de Evidencia Generadas:</strong> {result.proposals_created}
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
              <h4>Transcripción Extraída:</h4>
              <pre>{result.transcription}</pre>
            </div>

            {onOpenReviewQueue && result.proposals_created > 0 && (
              <button
                type="button"
                className="btn-review-jump"
                onClick={onOpenReviewQueue}
              >
                📋 Ir a la Cola de Revisión para Aprobar Hallazgos ({result.proposals_created})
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
              setBulkError(err instanceof Error ? err.message : "Error en importación masiva");
            } finally {
              setBulkLoading(false);
            }
          }}
        >
          <h3>📁 Importación masiva (JPG/PNG)</h3>
          <p className="panel-subtitle">Importa una carpeta local recursivamente y crea propuestas de revisión (sin cambios directos al árbol).</p>
          {bulkError && <div className="error-banner">{bulkError}</div>}
          <label>
            <span>Carpeta local:</span>
            <input type="text" value={bulkFolder} onChange={(e) => setBulkFolder(e.target.value)} placeholder="C:\ruta\a\carpeta" />
          </label>
          <div className="form-row">
            <label>
              <span>Modo:</span>
              <select value={bulkMode} onChange={(e) => setBulkMode(e.target.value as "selected_person" | "match_existing")}>
                <option value="selected_person">Persona seleccionada (Modo A)</option>
                <option value="match_existing">Coincidir personas existentes (Modo B)</option>
              </select>
            </label>
          </div>
          <button type="submit" className="btn-primary" disabled={bulkLoading || !bulkFolder.trim() || (bulkMode === "selected_person" && !subjectPersonId)}>
            {bulkLoading ? "Importando carpeta..." : "Importar carpeta JPG/PNG"}
          </button>
        </form>

        {bulkResult && (
          <div className="ingest-result-card">
            <div className="result-header">
              <span className="badge-success">✓ Importación masiva completada</span>
              <span className="media-id-tag">{bulkResult.run_id}</span>
            </div>
            <div className="result-meta">
              <p><strong>Descubiertos:</strong> {bulkResult.files_discovered}</p>
              <p><strong>Procesados:</strong> {bulkResult.files_processed}</p>
              <p><strong>Propuestas:</strong> {bulkResult.proposals_created}</p>
              <p><strong>No coincididos:</strong> {bulkResult.unmatched}</p>
              <p><strong>Duplicados omitidos:</strong> {bulkResult.duplicates_skipped}</p>
              <p><strong>Fallidos:</strong> {bulkResult.failed}</p>
            </div>
            <div className="transcript-preview">
              <h4>Detalle (ver detalles):</h4>
              <pre>{JSON.stringify(bulkResult.details, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
