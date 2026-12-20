import { useState } from "react";
import type { AiStatus } from "../lib/api";
import { fetchAiStatus } from "../lib/api";
import { guidanceLine, modelLine, noteLine, offLine, serverLine } from "../lib/ai-status";
import { useLocale } from "../lib/i18n";

interface AiStatusPanelProps {
  status: AiStatus | null;
  onStatusUpdated?: (status: AiStatus) => void;
  interactive?: boolean;
}

export function AiStatusPanel({
  status,
  onStatusUpdated,
  interactive = false,
}: AiStatusPanelProps) {
  const { t, locale } = useLocale();
  const [currentStatus, setCurrentStatus] = useState<AiStatus | null>(status);
  const [selectedBackend, setSelectedBackend] = useState<string>(
    status?.backend || "strata"
  );
  const [customUrl, setCustomUrl] = useState<string>(status?.base_url || "");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const active = currentStatus ?? status;

  async function handleProbe(backendName?: string, urlOverride?: string) {
    const backend = backendName || selectedBackend;
    const url = urlOverride !== undefined ? urlOverride : customUrl;
    setLoading(true);
    setError("");
    try {
      const res = await fetchAiStatus(backend, url || undefined, true);
      setCurrentStatus(res);
      if (onStatusUpdated) onStatusUpdated(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("ai.probeError"));
    } finally {
      setLoading(false);
    }
  }

  function handleSelectBackend(b: string) {
    setSelectedBackend(b);
    const defaultUrl = b === "lmstudio" ? "http://localhost:1234" : "http://127.0.0.1:47831";
    setCustomUrl(defaultUrl);
    handleProbe(b, defaultUrl);
  }

  if (active === null) {
    return (
      <section className="ai-status">
        <h2>{t("ai.title")}</h2>
        <p>{t("ai.notAsked")}</p>
      </section>
    );
  }

  return (
    <section className="ai-status">
      <h2>{t("ai.title")}</h2>

      {interactive && (
        <div className="ai-backend-controls">
          <div className="ai-backend-toggle-group">
            <button
              type="button"
              className={`btn-backend-choice ${selectedBackend === "strata" ? "active" : ""}`}
              onClick={() => handleSelectBackend("strata")}
            >
              Strata (127.0.0.1:47831)
            </button>
            <button
              type="button"
              className={`btn-backend-choice ${selectedBackend === "lmstudio" ? "active" : ""}`}
              onClick={() => handleSelectBackend("lmstudio")}
            >
              LM Studio (localhost:1234)
            </button>
          </div>

          <div className="ai-url-row">
            <input
              type="text"
              className="ai-url-input"
              value={customUrl}
              placeholder={
                selectedBackend === "lmstudio" ? "http://localhost:1234" : "http://127.0.0.1:47831"
              }
              onChange={(e) => setCustomUrl(e.target.value)}
            />
            <button
              type="button"
              className="btn-probe-server"
              onClick={() => handleProbe()}
              disabled={loading}
            >
              {loading ? t("ai.probing") : t("ai.probe")}
            </button>
          </div>
          {error && <div className="error-banner">{error}</div>}
        </div>
      )}

      <p className="ai-status-server">{serverLine(active, locale)}</p>

      {active.models.length > 0 && (
        <ul className="ai-status-models">
          {active.models.map((model) => (
            <li key={model.model_id}>{modelLine(model, locale)}</li>
          ))}
        </ul>
      )}

      <p className="ai-status-off">{offLine(active, locale)}</p>

      {noteLine(active) !== "" && <p className="ai-status-note">{noteLine(active)}</p>}
      {guidanceLine(active) !== "" && <p className="ai-status-guidance">{guidanceLine(active)}</p>}
      {active.cached && <p className="ai-status-cached">{t("ai.cached")}</p>}
    </section>
  );
}
