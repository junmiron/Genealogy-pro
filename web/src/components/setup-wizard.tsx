/** Desktop AI setup: first-run wizard and the Settings AI section (D9).
 *
 * One dialog, two entry points: the first-run gate in `App` and the AI settings button in the
 * header. Every choice shows its data-location notice before commit; the cloud key is masked,
 * never echoed after saving, and no cloud request includes it in any rendered text.
 */

import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  cancelModelDownload,
  fetchSetupStatus,
  saveCloudSetup,
  saveSetupChoice,
  startModelDownload,
  type SetupChoice,
  type SetupCloudResult,
  type SetupModel,
  type SetupStatus,
} from "../lib/api";
import { useLocale, type MessageKey } from "../lib/i18n";
import { Dialog } from "./dialog";

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  const gb = bytes / 1024 ** 3;
  if (gb >= 1) return `${gb.toFixed(1)} GB`;
  const mb = bytes / 1024 ** 2;
  return `${mb.toFixed(0)} MB`;
}

interface AiSetupDialogProps {
  open: boolean;
  onClose: () => void;
  onComplete?: (choice: SetupChoice) => void;
}

type Step = "choice" | "local" | "cloud";

function choiceLabel(choice: SetupChoice, t: (key: MessageKey) => string): string {
  if (choice === "local") return t("setup.choice.local");
  if (choice === "cloud") return t("setup.choice.cloud");
  return t("setup.choice.skip");
}

export function AiSetupDialog({ open, onClose, onComplete }: AiSetupDialogProps) {
  const { t } = useLocale();
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [step, setStep] = useState<Step>("choice");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [savingChoice, setSavingChoice] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [starting, setStarting] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  const [baseUrl, setBaseUrl] = useState("https://api.openai.com");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [cloudSaving, setCloudSaving] = useState(false);
  const [cloudResult, setCloudResult] = useState<SetupCloudResult | null>(null);

  const load = useCallback(async (): Promise<SetupStatus | null> => {
    setLoading(true);
    try {
      const next = await fetchSetupStatus();
      setStatus(next);
      setError("");
      return next;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("setup.loadError"));
      return null;
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (!open) return;
    setStep("choice");
    setError("");
    setConsent(false);
    setSelectedId(null);
    setCloudResult(null);
    setApiKey("");
    void load();
    // Only on open: a locale change must not reset the step in progress.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // Poll while a download or model start is in progress; stop as soon as it settles.
  const runtimeState = status?.runtime.state;
  useEffect(() => {
    if (!open) return;
    if (runtimeState !== "downloading" && runtimeState !== "starting") return;
    const timer = setInterval(() => {
      fetchSetupStatus()
        .then((next) => setStatus(next))
        .catch(() => undefined);
    }, 300);
    return () => clearInterval(timer);
  }, [open, runtimeState]);

  function enterLocal() {
    const pick =
      status?.recommendation.default ??
      status?.recommendation.cpu_opt_in ??
      status?.models[0]?.id ??
      null;
    setSelectedId(pick);
    setConsent(false);
    setError("");
    setStep("local");
  }

  async function handleSkip() {
    setSavingChoice(true);
    setError("");
    try {
      const next = await saveSetupChoice("skip");
      setStatus(next);
      onComplete?.("skip");
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("setup.loadError"));
    } finally {
      setSavingChoice(false);
    }
  }

  async function handleDownload() {
    if (!selectedId || !consent) return;
    setStarting(true);
    setError("");
    try {
      const result = await startModelDownload(selectedId, true);
      setStatus((prev) => (prev ? { ...prev, runtime: result.runtime } : prev));
      onComplete?.("local");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("setup.startFailed"));
    } finally {
      setStarting(false);
    }
  }

  async function handleCancelDownload() {
    setCancelling(true);
    setError("");
    try {
      const result = await cancelModelDownload();
      setStatus((prev) => (prev ? { ...prev, runtime: result.runtime } : prev));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("setup.startFailed"));
    } finally {
      setCancelling(false);
    }
  }

  async function handleCloudSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!baseUrl.trim() || !model.trim() || !apiKey.trim()) {
      setError(t("setup.cloudRequired"));
      return;
    }
    setCloudSaving(true);
    setError("");
    try {
      const result = await saveCloudSetup({
        base_url: baseUrl.trim(),
        model: model.trim(),
        api_key: apiKey,
      });
      setCloudResult(result);
      setApiKey("");
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              setup_choice: "cloud",
              cloud: {
                base_url: result.base_url,
                model: result.model,
                has_key: result.has_key,
              },
            }
          : prev
      );
      onComplete?.("cloud");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("setup.loadError"));
    } finally {
      setCloudSaving(false);
    }
  }

  function findModel(id: string | null): SetupModel | null {
    if (!id || !status) return null;
    return status.models.find((item) => item.id === id) ?? null;
  }

  const selected = findModel(selectedId);
  const runtime = status?.runtime;
  const runtimeModelName =
    findModel(runtime?.download_entry ?? null)?.display_name ??
    runtime?.download_entry ??
    selected?.display_name ??
    "";

  const title = status?.setup_choice ? t("setup.settingsTitle") : t("setup.title");

  return (
    <Dialog
      open={open}
      title={title}
      onClose={onClose}
      actions={
        step !== "choice" ? (
          <button type="button" className="btn-secondary" onClick={() => setStep("choice")}>
            {t("setup.back")}
          </button>
        ) : undefined
      }
    >
      {error !== "" && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      {status === null ? (
        <div>
          {loading ? (
            <p>{t("setup.loading")}</p>
          ) : (
            <button type="button" className="btn-secondary" onClick={() => void load()}>
              {t("setup.refresh")}
            </button>
          )}
        </div>
      ) : (
        <div className="setup-dialog">
          <p className="setup-notice">{t("setup.dataNotice")}</p>
          <p className="setup-library">
            {t("setup.libraryDir", { path: status.library_dir })}
          </p>

          {step === "choice" && (
            <section className="setup-choice-step">
              {status.setup_choice !== null && (
                <p className="setup-current">
                  {t("setup.currentChoice", {
                    choice: choiceLabel(status.setup_choice, t),
                  })}
                </p>
              )}
              <h4>{t("setup.choicePrompt")}</h4>
              <div
                className="setup-choices"
                role="group"
                aria-label={t("setup.choicePrompt")}
              >
                <button type="button" className="setup-choice" onClick={enterLocal}>
                  <strong>{t("setup.choice.local")}</strong>
                  <span>{t("setup.choice.localDesc")}</span>
                </button>
                <button
                  type="button"
                  className="setup-choice"
                  onClick={() => {
                    setError("");
                    setStep("cloud");
                  }}
                >
                  <strong>{t("setup.choice.cloud")}</strong>
                  <span>{t("setup.choice.cloudDesc")}</span>
                </button>
                <button
                  type="button"
                  className="setup-choice"
                  onClick={() => void handleSkip()}
                  disabled={savingChoice}
                >
                  <strong>{t("setup.choice.skip")}</strong>
                  <span>{t("setup.choice.skipDesc")}</span>
                </button>
              </div>
            </section>
          )}

          {step === "local" && (
            <section className="setup-local-step">
              <h4>{t("setup.localTitle")}</h4>
              <p className="setup-notice">{t("setup.localNotice")}</p>

              <div className="setup-hardware">
                <h5>{t("setup.hardwareTitle")}</h5>
                {status.hardware.usable_gpu ? (
                  <p>
                    {t("setup.hardwareVram", {
                      name: status.hardware.usable_gpu.name,
                      vram: formatBytes(status.hardware.usable_gpu.dedicated_vram_bytes),
                    })}
                  </p>
                ) : (
                  <p>{t("setup.hardwareNone")}</p>
                )}
                <p>{t("setup.ram", { ram: formatBytes(status.hardware.ram_bytes) })}</p>
              </div>

              {status.recommendation.default !== null ? (
                <p className="setup-recommendation">
                  {t("setup.recommended", {
                    model:
                      findModel(status.recommendation.default)?.display_name ??
                      status.recommendation.default,
                  })}
                </p>
              ) : (
                <p className="setup-recommendation">{t("setup.noDefault")}</p>
              )}

              <div
                className="setup-models"
                role="radiogroup"
                aria-label={t("setup.catalogTitle")}
              >
                {status.models.map((item) => (
                  <label key={item.id} className="setup-model-option">
                    <input
                      type="radio"
                      name="setup-model"
                      value={item.id}
                      checked={selectedId === item.id}
                      onChange={() => {
                        setSelectedId(item.id);
                        setConsent(false);
                      }}
                    />
                    <span>
                      <strong>{item.display_name}</strong>{" "}
                      <span className="setup-model-meta">
                        {t("setup.size", { size: formatBytes(item.total_bytes) })} ·{" "}
                        {t("setup.context", { context: item.context })} ·{" "}
                        {t("setup.license", { license: item.license })}
                      </span>
                    </span>
                  </label>
                ))}
              </div>

              {selected !== null && (
                <div className="setup-consent">
                  <label>
                    <input
                      type="checkbox"
                      checked={consent}
                      onChange={(event) => setConsent(event.target.checked)}
                    />
                    <span>
                      {t("setup.consent", {
                        license: selected.license,
                        model: selected.display_name,
                        size: formatBytes(selected.total_bytes),
                      })}
                    </span>
                  </label>
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={!consent || starting}
                    onClick={() => void handleDownload()}
                  >
                    {starting ? t("setup.starting") : t("setup.download")}
                  </button>
                </div>
              )}

              {runtime && runtime.state === "downloading" && (
                <div className="setup-progress" role="status">
                  <p>
                    {t("setup.downloading", {
                      model: runtimeModelName,
                      received: formatBytes(runtime.bytes_received),
                      total: formatBytes(runtime.total_bytes),
                    })}
                  </p>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={cancelling}
                    onClick={() => void handleCancelDownload()}
                  >
                    {t("setup.cancelDownload")}
                  </button>
                </div>
              )}

              {runtime && runtime.state === "starting" && (
                <p className="setup-progress" role="status">
                  {t("setup.starting")}
                </p>
              )}

              {runtime && runtime.state === "ready" && (
                <p className="setup-progress" role="status">
                  {t("setup.ready", { model: runtime.model_id ?? runtimeModelName })}
                </p>
              )}

              {runtime && runtime.state === "stopped" && (
                <p className="setup-progress" role="status">
                  {t("setup.stopped")}
                </p>
              )}

              {runtime && runtime.state === "failed" && (
                <div className="setup-progress" role="alert">
                  <p>
                    {t("setup.failedDetail", { reason: runtime.reason ?? "" })}
                  </p>
                  {runtime.guidance && (
                    <p>{t("setup.guidance", { guidance: runtime.guidance })}</p>
                  )}
                </div>
              )}
            </section>
          )}

          {step === "cloud" && (
            <section className="setup-cloud-step">
              <h4>{t("setup.cloudTitle")}</h4>
              <p className="setup-notice">{t("setup.cloudNotice")}</p>
              <form className="setup-cloud-form" onSubmit={(event) => void handleCloudSubmit(event)}>
                <label>
                  <span>{t("setup.baseUrl")}</span>
                  <input
                    type="url"
                    required
                    value={baseUrl}
                    onChange={(event) => setBaseUrl(event.target.value)}
                  />
                </label>
                <label>
                  <span>{t("setup.model")}</span>
                  <input
                    type="text"
                    required
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                  />
                </label>
                <label>
                  <span>{t("setup.apiKey")}</span>
                  <input
                    type="password"
                    autoComplete="off"
                    required
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                  />
                </label>
                {status.cloud.has_key && (
                  <p className="setup-key-saved">{t("setup.apiKeySaved")}</p>
                )}
                <button type="submit" className="btn-primary" disabled={cloudSaving}>
                  {cloudSaving ? t("setup.saving") : t("setup.saveTest")}
                </button>
              </form>

              {cloudResult !== null && (
                <div className="setup-cloud-result" role="status">
                  <p>
                    {cloudResult.available
                      ? t("setup.cloudReachable")
                      : t("setup.cloudUnreachable")}
                  </p>
                  {cloudResult.available ? (
                    <p>
                      {t("setup.testOk", {
                        base: cloudResult.base_url,
                        models: cloudResult.models.join(", ") || t("setup.noModels"),
                      })}
                    </p>
                  ) : (
                    <p>
                      {t("setup.testFailed", {
                        base: cloudResult.base_url,
                        reason: cloudResult.reason ?? "",
                      })}
                    </p>
                  )}
                  {cloudResult.guidance && (
                    <p>{t("setup.guidance", { guidance: cloudResult.guidance })}</p>
                  )}
                  <button type="button" className="btn-primary" onClick={onClose}>
                    {t("setup.done")}
                  </button>
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </Dialog>
  );
}
