import { useState, useRef } from "react";
import { DocumentIntakeResult, ingestDocument } from "../lib/api";

interface DocumentIngestPanelProps {
  knownPeople?: { id: string; label: string }[];
  onOpenReviewQueue?: () => void;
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
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DocumentIntakeResult | null>(null);

  function cleanPathString(val: string): string {
    return val.trim().replace(/^["']|["']$/g, "").trim();
  }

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

    if (activeMode === "file_explorer") {
      if (!selectedFile || !fileBase64) {
        setError("Por favor seleccione un archivo usando el explorador de archivos.");
        return;
      }
    } else {
      const cleaned = cleanPathString(filePath);
      if (!cleaned) {
        setError("Por favor indique la ruta del archivo local o use el explorador de archivos.");
        return;
      }
    }

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const payload =
        activeMode === "file_explorer"
          ? {
              file_content_base64: fileBase64,
              file_name: selectedFile?.name || "documento_adjunto.jpg",
              document_type: docType,
              subject_person_id: subjectPersonId || undefined,
              title: title.trim() || undefined,
              raw_text: manualText.trim() || undefined,
              ai_backend: aiBackend === "auto" ? undefined : aiBackend,
            }
          : {
              file_path: cleanPathString(filePath),
              document_type: docType,
              subject_person_id: subjectPersonId || undefined,
              title: title.trim() || undefined,
              raw_text: manualText.trim() || undefined,
              ai_backend: aiBackend === "auto" ? undefined : aiBackend,
            };

      const res = await ingestDocument(payload);
      setResult(res);
      handleClearFile();
      setFilePath("");
      setTitle("");
      setManualText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error procesando archivo local");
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
          El modelo de visión local (VLM) transcribe el documento y propone automáticamente hechos para el árbol.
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
            <span>Transcripción Manual o Pistas Paleográficas (Opcional):</span>
            <textarea
              rows={3}
              placeholder="Deje vacío para que el modelo VLM local transcriba la imagen automáticamente..."
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
            />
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
    </section>
  );
}
