import { useEffect, useState } from "react";
import { ConsistencyFinding, ConsistencyReport, fetchTreeConsistency } from "../lib/api";

interface ConsistencyPanelProps {
  onSelectPerson?: (personId: string) => void;
}

export function ConsistencyPanel({ onSelectPerson }: ConsistencyPanelProps) {
  const [report, setReport] = useState<ConsistencyReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<"all" | "error" | "warning" | "info">("all");

  async function runCheck() {
    setLoading(true);
    setError("");
    try {
      const data = await fetchTreeConsistency();
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error ejecutando verificación de coherencia");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    runCheck();
  }, []);

  const findings: ConsistencyFinding[] = report
    ? filter === "all"
      ? report.findings
      : report.findings.filter((f) => f.severity === filter)
    : [];

  return (
    <section className="consistency-panel" aria-label="tree consistency checker">
      <div className="panel-header">
        <div className="header-title-row">
          <h2>🛡️ Verificador de Coherencia Genealógica</h2>
          <button type="button" className="btn-refresh" onClick={runCheck} disabled={loading}>
            {loading ? "Verificando árbol..." : "🔄 Re-verificar Árbol"}
          </button>
        </div>
        <p className="panel-subtitle">
          Auditoría biológica y cronológica automática para detectar anomalías, nacimientos imposibles,
          anacronismos y discrepancias en fechas de vida.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {report && (
        <div className="consistency-summary-grid">
          <div className="summary-card total" onClick={() => setFilter("all")}>
            <span className="summary-count">{report.total_count}</span>
            <span className="summary-label">Total Hallazgos</span>
          </div>
          <div
            className={`summary-card error ${filter === "error" ? "active" : ""}`}
            onClick={() => setFilter("error")}
          >
            <span className="summary-count">{report.error_count}</span>
            <span className="summary-label">Errores Críticos</span>
          </div>
          <div
            className={`summary-card warning ${filter === "warning" ? "active" : ""}`}
            onClick={() => setFilter("warning")}
          >
            <span className="summary-count">{report.warning_count}</span>
            <span className="summary-label">Advertencias Biológicas</span>
          </div>
          <div
            className={`summary-card info ${filter === "info" ? "active" : ""}`}
            onClick={() => setFilter("info")}
          >
            <span className="summary-count">{report.info_count}</span>
            <span className="summary-label">Avisos Informativos</span>
          </div>
        </div>
      )}

      <div className="filter-tabs">
        <button
          type="button"
          className={filter === "all" ? "tab-active" : ""}
          onClick={() => setFilter("all")}
        >
          Todos ({report?.total_count ?? 0})
        </button>
        <button
          type="button"
          className={filter === "error" ? "tab-active" : ""}
          onClick={() => setFilter("error")}
        >
          Errores ({report?.error_count ?? 0})
        </button>
        <button
          type="button"
          className={filter === "warning" ? "tab-active" : ""}
          onClick={() => setFilter("warning")}
        >
          Advertencias ({report?.warning_count ?? 0})
        </button>
      </div>

      {loading && <p className="loading-state">Analizando base de datos genealógica...</p>}

      {!loading && report && findings.length === 0 && (
        <div className="all-clean-card">
          <span className="clean-icon">✅</span>
          <h3>Árbol 100% Coherente</h3>
          <p>
            No se detectaron discrepancias cronológicas ni anomalías biológicas para el filtro
            seleccionado.
          </p>
        </div>
      )}

      <div className="findings-list">
        {findings.map((f, idx) => (
          <div key={`${f.code}-${f.person_id}-${idx}`} className={`finding-card severity-${f.severity}`}>
            <div className="finding-badge-row">
              <span className={`badge-severity badge-${f.severity || "info"}`}>{(f.severity || "info").toUpperCase()}</span>
              <span className="badge-code">{f.code}</span>
            </div>

            <h4 className="finding-person">
              <strong>{f.person_name}</strong>
              {f.relative_name && <span className="relative-info"> — Pariente: {f.relative_name}</span>}
            </h4>

            <p className="finding-msg">{f.message}</p>

            <div className="finding-actions">
              {onSelectPerson && (
                <button
                  type="button"
                  className="btn-inspect"
                  onClick={() => onSelectPerson(f.person_id)}
                >
                  🔍 Ver Persona en Árbol
                </button>
              )}
              {f.relative_id && onSelectPerson && (
                <button
                  type="button"
                  className="btn-inspect-sub"
                  onClick={() => onSelectPerson(f.relative_id!)}
                >
                  Ver Pariente Relacionado
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
