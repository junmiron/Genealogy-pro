import { useState } from "react";
import {
  GedcomOperationResponse,
  importGedcom,
  inspectGedcom,
} from "../lib/api";
import { useLocale } from "../lib/i18n";
import { Dialog } from "./dialog";

interface GedcomStudioModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImportComplete?: () => void;
  /** Refreshes the workspace after an import; replaces a full page reload. */
  onRefresh?: () => void;
}

export function GedcomStudioModal({
  isOpen,
  onClose,
  onImportComplete,
  onRefresh,
}: GedcomStudioModalProps) {
  const { t } = useLocale();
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
      setError(t("gedcom.fileReadError"));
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
        setError(t("gedcom.selectFileFirst"));
        setLoading(false);
        return;
      }
      if (activeMode === "path_input" && !filePath.trim()) {
        setError(t("gedcom.pathRequired"));
        setLoading(false);
        return;
      }

      const res = await inspectGedcom(payload);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("gedcom.inspectError"));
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
      setError(err instanceof Error ? err.message : t("gedcom.importError"));
    } finally {
      setLoading(false);
    }
  }

  return (
    <Dialog
      open={isOpen}
      title={t("gedcom.title")}
      onClose={onClose}
    >
        <div className="gedcom-intro-box">
          <p>{t("gedcom.intro")}</p>
        </div>

        {/* Input Mode Selector */}
        <div className="gedcom-mode-tabs">
          <button
            type="button"
            className={`mode-tab-btn ${activeMode === "file_upload" ? "active" : ""}`}
            onClick={() => setActiveMode("file_upload")}
          > {t("gedcom.uploadTab")}
          </button>
          <button
            type="button"
            className={`mode-tab-btn ${activeMode === "path_input" ? "active" : ""}`}
            onClick={() => setActiveMode("path_input")}
          > {t("gedcom.pathTab")}
          </button>
        </div>

        {activeMode === "file_upload" ? (
          <div className="gedcom-file-dropzone">
            <label className="file-input-label">
              <span>{t("gedcom.selectFile")}</span>
              <input
                type="file"
                accept=".ged,.gedcom"
                onChange={handleFileSelected}
                className="file-input"
              />
            </label>
            {selectedFileName && (
              <div className="file-selected-badge">
                {t("gedcom.fileLoaded", {
                  name: selectedFileName,
                  size: (fileContent.length / 1024).toFixed(1),
                })}
              </div>
            )}
          </div>
        ) : (
          <div className="gedcom-path-input-group">
            <label>
              <span>{t("gedcom.pathLabel")}</span>
              <input
                type="text"
                className="gedcom-path-field"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
                placeholder={t("gedcom.pathPlaceholder")}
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
            {loading ? t("gedcom.analyzing") : t("gedcom.inspect")}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => handleImport(true)}
            disabled={loading}
          > {t("gedcom.dryRun")}
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={() => handleImport(false)}
            disabled={loading}
          > {t("gedcom.importAction")}
          </button>
        </div>

        {/* Operation Report */}
        {result && (
          <div className="gedcom-report-box">
            <div className="report-header">
              <span className={`badge ${result.success ? "badge-success" : "badge-offline"}`}>
                {result.dry_run
                  ? t("gedcom.successDryRun")
                  : result.success
                  ? t("gedcom.successImport")
                  : t("gedcom.successWarnings")}
              </span>
              <span className="file-tag">{result.file_name}</span>
            </div>

            <div className="report-stats-grid">
              <div className="stat-card">
                <strong>{result.total_persons}</strong>
                <span>{t("gedcom.statPersons")}</span>
              </div>
              <div className="stat-card">
                <strong>{result.total_families}</strong>
                <span>{t("gedcom.statFamilies")}</span>
              </div>
              <div className="stat-card">
                <strong>{result.total_sources}</strong>
                <span>{t("gedcom.statSources")}</span>
              </div>
              <div className="stat-card">
                <strong>{result.warning_count}</strong>
                <span>{t("gedcom.statWarnings")}</span>
              </div>
            </div>

            {/* Counts detail if real import */}
            {Object.keys(result.created_counts).length > 0 && (
              <div className="report-counts-detail">
                <h4>{t("gedcom.detailTitle")}</h4>
                <ul>
                  {Object.entries(result.created_counts).map(([kind, count]) => (
                    <li key={kind}>
                      <strong>{kind}:</strong> {t("gedcom.created", { count })}
                      {result.updated_counts[kind] ? `, ${t("gedcom.updated", { count: result.updated_counts[kind] })}` : ""}
                      {result.reused_counts[kind] ? `, ${t("gedcom.reused", { count: result.reused_counts[kind] })}` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Findings if any */}
            {result.findings.length > 0 && (
              <div className="report-findings-box">
                <h4>{t("gedcom.findingsTitle", { count: result.findings.length })}</h4>
                <div className="findings-scroll-list">
                  {result.findings.slice(0, 10).map((f, idx) => (
                    <div key={idx} className={`finding-item finding-${f.severity.toLowerCase()}`}>
                      <span className="finding-badge">{f.code}</span>
                      <span className="finding-msg">{f.message}</span>
                      {f.line_no && <span className="finding-line">{t("gedcom.line", { line: f.line_no })}</span>}
                    </div>
                  ))}
                  {result.findings.length > 10 && (
                    <p className="findings-more">
                      {t("gedcom.moreFindings", { count: result.findings.length - 10 })}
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
                    onRefresh?.();
                  }}
                > {t("gedcom.viewTree")}
                </button>
              </div>
            )}
          </div>
        )}
    </Dialog>
  );
}
