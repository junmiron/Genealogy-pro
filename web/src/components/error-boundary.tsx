import { Component, ErrorInfo, ReactNode } from "react";
import { activateWorkspaceTree } from "../lib/api";
import { useLocale } from "../lib/i18n";

interface Props {
  children: ReactNode;
  fallbackTitle?: string;
}

interface State {
  hasError: boolean;
  error: Error | null;
  recovering: boolean;
}

function ErrorFallback({
  title,
  error,
  recovering,
  onRetry,
  onReset,
}: {
  title?: string;
  error: Error | null;
  recovering: boolean;
  onRetry: () => void;
  onReset: () => void;
}) {
  const { t } = useLocale();
  return (
    <div className="error-boundary-card" role="alert">
      <h2>{title || t("errorBoundary.title")}</h2>
      <p className="error-boundary-message">{t("errorBoundary.message")}</p>
      <pre className="error-boundary-pre">{error?.message || t("errorBoundary.unknown")}</pre>
      <div className="error-boundary-actions">
        <button type="button" className="btn-danger" onClick={onRetry} disabled={recovering}>
          {t("errorBoundary.retry")}
        </button>
        <button type="button" className="btn-secondary" onClick={onReset} disabled={recovering}>
          {recovering ? t("errorBoundary.restoring") : t("errorBoundary.resetTree")}
        </button>
      </div>
    </div>
  );
}

export class ErrorBoundary extends Component<Props, State> {
  public override state: State = {
    hasError: false,
    error: null,
    recovering: false,
  };

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error, recovering: false };
  }

  public override componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("ErrorBoundary caught an unhandled error:", error, errorInfo);
  }

  private handleRetry = () => {
    this.setState({ hasError: false, error: null, recovering: false });
  };

  private handleResetToDefaultTree = async () => {
    this.setState({ recovering: true });
    try {
      await activateWorkspaceTree("default");
    } catch (e) {
      console.warn("Could not activate default tree, reloading anyway:", e);
    } finally {
      window.location.reload();
    }
  };

  public override render() {
    if (this.state.hasError) {
      return (
        <ErrorFallback
          title={this.props.fallbackTitle}
          error={this.state.error}
          recovering={this.state.recovering}
          onRetry={this.handleRetry}
          onReset={() => void this.handleResetToDefaultTree()}
        />
      );
    }

    return this.props.children;
  }
}
