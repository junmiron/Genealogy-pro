import { Component, ErrorInfo, ReactNode } from "react";
import { activateWorkspaceTree } from "../lib/api";

interface Props {
  children: ReactNode;
  fallbackTitle?: string;
}

interface State {
  hasError: boolean;
  error: Error | null;
  recovering: boolean;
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
        <div className="error-boundary-card" role="alert" style={{
          padding: "2rem",
          margin: "1.5rem",
          background: "#fff1f2",
          border: "2px solid #fecdd3",
          borderRadius: "12px",
          color: "#9f1239",
          boxShadow: "0 4px 12px rgba(0,0,0,0.05)"
        }}>
          <h2 style={{ margin: "0 0 0.75rem", fontSize: "1.3rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <span>⚠️</span> {this.props.fallbackTitle || "Error al cargar el panel"}
          </h2>
          <p style={{ margin: "0 0 1rem", fontSize: "0.95rem", lineHeight: "1.5", color: "#881337" }}>
            Se produjo un problema al renderizar esta sección (posiblemente debido a datos de árbol vacíos o incompatibles):
          </p>
          <pre style={{
            background: "#ffe4e6",
            padding: "0.75rem 1rem",
            borderRadius: "6px",
            fontSize: "0.85rem",
            overflowX: "auto",
            margin: "0 0 1.25rem",
            color: "#be123c",
            fontFamily: "monospace"
          }}>
            {this.state.error?.message || "Error desconocido"}
          </pre>
          <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={this.handleRetry}
              disabled={this.state.recovering}
              style={{
                background: "#e11d48",
                color: "#fff",
                border: "none",
                padding: "0.5rem 1.25rem",
                borderRadius: "6px",
                fontWeight: 600,
                cursor: "pointer"
              }}
            >
              🔄 Reintentar
            </button>
            <button
              type="button"
              onClick={this.handleResetToDefaultTree}
              disabled={this.state.recovering}
              style={{
                background: "#0284c7",
                color: "#fff",
                border: "none",
                padding: "0.5rem 1.25rem",
                borderRadius: "6px",
                fontWeight: 600,
                cursor: "pointer"
              }}
            >
              {this.state.recovering ? "Restaurando..." : "🌳 Volver al Árbol Predeterminado (Default Tree)"}
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
