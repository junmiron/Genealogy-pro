import { useEffect, useState } from "react";
import { ConsistencyFinding, ConsistencyReport, fetchTreeConsistency } from "../lib/api";
import { useLocale } from "../lib/i18n";

interface ConsistencyPanelProps {
  onSelectPerson?: (personId: string) => void;
}

export function ConsistencyPanel({ onSelectPerson }: ConsistencyPanelProps) {
  const { t } = useLocale();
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
      setError(err instanceof Error ? err.message : t("coherence.error"));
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
    <section className="consistency-panel" aria-label={t("coherence.aria")}>
      <div className="panel-header">
        <div className="header-title-row">
          <h2>{t("coherence.title")}</h2>
          <button type="button" className="btn-refresh" onClick={runCheck} disabled={loading}>
            {loading ? t("coherence.checking") : t("coherence.recheck")}
          </button>
        </div>
        <p className="panel-subtitle">{t("coherence.subtitle")}</p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {report && (
        <div className="consistency-summary-grid">
          <div className="summary-card total" onClick={() => setFilter("all")}>
            <span className="summary-count">{report.total_count}</span>
            <span className="summary-label">{t("coherence.total")}</span>
          </div>
          <div
            className={`summary-card error ${filter === "error" ? "active" : ""}`}
            onClick={() => setFilter("error")}
          >
            <span className="summary-count">{report.error_count}</span>
            <span className="summary-label">{t("coherence.errors")}</span>
          </div>
          <div
            className={`summary-card warning ${filter === "warning" ? "active" : ""}`}
            onClick={() => setFilter("warning")}
          >
            <span className="summary-count">{report.warning_count}</span>
            <span className="summary-label">{t("coherence.warnings")}</span>
          </div>
          <div
            className={`summary-card info ${filter === "info" ? "active" : ""}`}
            onClick={() => setFilter("info")}
          >
            <span className="summary-count">{report.info_count}</span>
            <span className="summary-label">{t("coherence.infos")}</span>
          </div>
        </div>
      )}

      <div className="filter-tabs">
        <button
          type="button"
          className={filter === "all" ? "tab-active" : ""}
          onClick={() => setFilter("all")}
        >
          {t("coherence.all", { count: report?.total_count ?? 0 })}
        </button>
        <button
          type="button"
          className={filter === "error" ? "tab-active" : ""}
          onClick={() => setFilter("error")}
        >
          {t("coherence.errorsTab", { count: report?.error_count ?? 0 })}
        </button>
        <button
          type="button"
          className={filter === "warning" ? "tab-active" : ""}
          onClick={() => setFilter("warning")}
        >
          {t("coherence.warningsTab", { count: report?.warning_count ?? 0 })}
        </button>
      </div>

      {loading && <p className="loading-state">{t("coherence.analyzing")}</p>}

      {!loading && report && findings.length === 0 && (
        <div className="all-clean-card">
          <span className="clean-icon">✓</span>
          <h3>{t("coherence.cleanTitle")}</h3>
          <p>{t("coherence.cleanNote")}</p>
        </div>
      )}

      <div className="findings-list">
        {findings.map((f, idx) => (
          <div key={`${f.code}-${f.person_id}-${idx}`} className={`finding-card severity-${f.severity}`}>
            <div className="finding-badge-row">
              <span className={`badge-severity badge-${f.severity || "info"}`}>{t(`severity.${f.severity || "info"}` as "severity.error" | "severity.warning" | "severity.info")}</span>
              <span className="badge-code">{f.code}</span>
            </div>

            <h4 className="finding-person">
              <strong>{f.person_name}</strong>
              {f.relative_name && (
                <span className="relative-info">
                  {" "}
                  — {t("coherence.relative", { name: f.relative_name })}
                </span>
              )}
            </h4>

            <p className="finding-msg">{f.message}</p>

            <div className="finding-actions">
              {onSelectPerson && (
                <button
                  type="button"
                  className="btn-inspect"
                  onClick={() => onSelectPerson(f.person_id)}
                >
                  {t("coherence.inspect")}
                </button>
              )}
              {f.relative_id && onSelectPerson && (
                <button
                  type="button"
                  className="btn-inspect-sub"
                  onClick={() => onSelectPerson(f.relative_id!)}
                >
                  {t("coherence.inspectRelative")}
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
