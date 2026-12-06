import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DocumentIngestPanel } from "./document-ingest-panel";

describe("DocumentIngestPanel", () => {
  it("renders the document intake panel with file explorer mode and tabs", () => {
    const knownPeople = [
      { id: "PER-100", label: "Stanislaw Polonia (1890-1960)" },
      { id: "PER-101", label: "Maria Kowalska (1895-1972)" },
    ];

    const html = renderToString(<DocumentIngestPanel knownPeople={knownPeople} />);

    // Header & description
    expect(html).toContain("Ingesta de Archivos Locales &amp; Transcripción VLM");
    expect(html).toContain("Incorpore partidas de nacimiento, defunción");

    // Mode Selector Tabs
    expect(html).toContain("Explorador de Archivos (Recomendado)");
    expect(html).toContain("Ruta Local en Disco");

    // File Explorer Dropzone & Browse button
    expect(html).toContain("ingest-dropzone");
    expect(html).toContain("Arrastre su documento aquí o pulse para abrir el explorador");
    expect(html).toContain("Examinar archivos en tu equipo...");

    // Options & People
    expect(html).toContain("Partida de Nacimiento / Bautismo");
    expect(html).toContain("Acta de Matrimonio");
    expect(html).toContain("Partida de Defunción / Entierro");
    expect(html).toContain("Stanislaw Polonia");
    expect(html).toContain("Maria Kowalska");

    // VLM Backends & Model selection
    expect(html).toContain("Auto-detectar (Strata / LM Studio)");
    expect(html).toContain("LM Studio (localhost:1234)");
    expect(html).toContain("Strata (127.0.0.1:47831)");
    expect(html).toContain("Modelo de Visión (VLM) / Inferencia:");
    expect(html).toContain("Actualizar");

    // Action button
    expect(html).toContain("Procesar Documento con VLM");
  });
});
