import { useState } from "react";
import {
  GedcomOperationResponse,
  importGedcom,
  inspectGedcom,
} from "../lib/api";

interface GedcomStudioModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImportComplete?: () => void;
}

export function GedcomStudioModal({
  isOpen,
  onClose,
  onImportComplete,
}: GedcomStudioModalProps) {
  const [filePath, setFilePath] = useState(
    "tests/fixtures/gedcom/myheritage_sample/o3zdwk_0880415ab6qjd250aj39cw_A.ged"
  );
  const [fileContent, setFileContent] = useState("");
  const [selectedFileName, setSelectedFileName] = useState("");
  const [activeMode, setActiveMode] = useState<"file_upload" | "path_input">(
    "file_upload"
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<GedcomOperationResponse | null>(null);

  if (!isOpen) return null;

  function handleFileSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setSelectedFileName(file.name);
    setError("");
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = event.target?.result as string;
      setFileContent(text || "");
    };
    reader.onerror = () => {
      setError("No se pudo leer el archivo seleccionado.");
    };
    reader.readAsText(file, "utf-8");
  }

  async function handleInspect(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");
    setResult(null);

    try {
      const payload =
        activeMode === "file_upload"
          ? { gedcom_content: fileContent }
          : { file_path: filePath.trim() };

      if (activeMode === "file_upload" && !fileContent.trim()) {
        setError("Por favor seleccione un archivo .ged primero.");
        setLoading(false);
        return;
      }
      if (activeMode === "path_input" && !filePath.trim()) {
        setError("Por favor indique la ruta local del archivo .ged.");
        setLoading(false);
        return;
      }

      const res = await inspectGedcom(payload);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error inspeccionando archivo GEDCOM");
    } finally {
      setLoading(false);
    }
  }

  async function handleImport(dryRun: boolean) {
    setLoading(true);
    setError("");

    try {
      const payload =
        activeMode === "file_upload"
          ? {
              gedcom_content: fileContent,
              file_name: selectedFileName || "uploaded_tree.ged",
              dry_run: dryRun,
            }
          : {
              file_path: filePath.trim(),
              dry_run: dryRun,
            };

      const res = await importGedcom(payload);
      setResult(res);
      if (!dryRun && res.success) {
        if (onImportComplete) onImportComplete();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error importando archivo GEDCOM");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal-dialog gedcom-modal">
        <div className="modal-header">
          <h3>📦 Importar Archivo GEDCOM (MyHeritage / FamilySearch / Estándar)</h3>
          <button type="button" className="btn-close" onClick={onClose}>
            ✕
          </button>
        </div>

        <div className="gedcom-intro-box">
          <p>
            Importe árboles genealógicos en formato <strong>GEDCOM 5.5.1</strong> con
            preservación 100% fiel de <em>vendor tags</em> (MyHeritage, Family Tree Builder,
            fotografías vinculadas, identificadores <code>_UID</code>).
          </p>
        </div>

        {/* Input Mode Selector */}
        <div className="gedcom-mode-tabs">
          <button
            type="button"
            className={`mode-tab-btn ${activeMode === "file_upload" ? "active" : ""}`}
            onClick={() => setActiveMode("file_upload")}
          >
            📂 Subir Archivo desde tu Equipo (.ged)
          </button>
          <button
            type="button"
            className={`mode-tab-btn ${activeMode === "path_input" ? "active" : ""}`}
            onClick={() => setActiveMode("path_input")}
          >
            💻 Indicar Ruta Local en Disco
          </button>
        </div>

        {activeMode === "file_upload" ? (
          <div className="gedcom-file-dropzone">
            <label className="file-input-label">
              <span>Seleccione archivo .ged:</span>
              <input
                type="file"
                accept=".ged,.gedcom"
                onChange={handleFileSelected}
                className="file-input"
              />
            </label>
            {selectedFileName && (
              <div className="file-selected-badge">
                ✓ Archivo cargado: <strong>{selectedFileName}</strong> (
                {(fileContent.length / 1024).toFixed(1)} KB)
              </div>
            )}
          </div>
        ) : (
          <div className="gedcom-path-input-group">
            <label>
              <span>Ruta del Archivo GEDCOM:</span>
              <input
                type="text"
                className="gedcom-path-field"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
                placeholder="ej. tests/fixtures/gedcom/myheritage_sample/o3zdwk_0880415ab6qjd250aj39cw_A.ged"
              />
            </label>
          </div>
        )}

        {error && <div className="error-banner">{error}</div>}

        {/* Action Controls */}
        <div className="gedcom-action-row">
          <button
            type="button"
            className="btn-secondary"
            onClick={handleInspect}
            disabled={loading}
          >
            {loading ? "Analizando..." : "🔍 Inspeccionar & Diagnosticar (Sin Escribir)"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => handleImport(true)}
            disabled={loading}
          >
            🛡️ Simulación (Dry-Run Seguro)
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={() => handleImport(false)}
            disabled={loading}
          >
            📥 Importar al Árbol Activo
          </button>
        </div>

        {/* Operation Report */}
        {result && (
          <div className="gedcom-report-box">
            <div className="report-header">
              <span className={`badge ${result.success ? "badge-success" : "badge-offline"}`}>
                {result.dry_run
                  ? "✓ Simulación Exitosa (Sin cambios persistidos)"
                  : result.success
                  ? "✓ Importación Completada con Éxito"
                  : "⚠️ Importación con Observaciones"}
              </span>
              <span className="file-tag">{result.file_name}</span>
            </div>

            <div className="report-stats-grid">
              <div className="stat-card">
                <strong>{result.total_persons}</strong>
                <span>Personas Detectadas</span>
              </div>
              <div className="stat-card">
                <strong>{result.total_families}</strong>
                <span>Familias / Vínculos</span>
              </div>
              <div className="stat-card">
                <strong>{result.total_sources}</strong>
                <span>Fuentes & Citas</span>
              </div>
              <div className="stat-card">
                <strong>{result.warning_count}</strong>
                <span>Avisos de Reparación</span>
              </div>
            </div>

            {/* Counts detail if real import */}
            {Object.keys(result.created_counts).length > 0 && (
              <div className="report-counts-detail">
                <h4>Detalle de Entidades Procesadas:</h4>
                <ul>
                  {Object.entries(result.created_counts).map(([kind, count]) => (
                    <li key={kind}>
                      <strong>{kind}:</strong> {count} creados
                      {result.updated_counts[kind] ? `, ${result.updated_counts[kind]} actualizados` : ""}
                      {result.reused_counts[kind] ? `, ${result.reused_counts[kind]} reutilizados` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Findings if any */}
            {result.findings.length > 0 && (
              <div className="report-findings-box">
                <h4>Observaciones de Formato & Normalización ({result.findings.length}):</h4>
                <div className="findings-scroll-list">
                  {result.findings.slice(0, 10).map((f, idx) => (
                    <div key={idx} className={`finding-item finding-${f.severity.toLowerCase()}`}>
                      <span className="finding-badge">{f.code}</span>
                      <span className="finding-msg">{f.message}</span>
                      {f.line_no && <span className="finding-line">Línea {f.line_no}</span>}
                    </div>
                  ))}
                  {result.findings.length > 10 && (
                    <p className="findings-more">
                      ... y {result.findings.length - 10} observaciones adicionales corregidas automáticamente.
                    </p>
                  )}
                </div>
              </div>
            )}

            {!result.dry_run && result.success && (
              <div className="import-success-actions">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    onClose();
                    window.location.reload();
                  }}
                >
                  🌳 Ver Árbol Genealógico Actualizado
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
