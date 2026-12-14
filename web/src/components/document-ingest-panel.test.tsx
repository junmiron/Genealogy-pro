import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ArrivalSummary, DocumentIngestPanel, canSubmitWithoutFile } from "./document-ingest-panel";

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

describe("arrival records", () => {
  it("pasted text alone can be submitted for an arrival type, and only there", () => {
    expect(canSubmitWithoutFile("immigration_record", "Apellido\tNombre")).toBe(true);
    expect(canSubmitWithoutFile("immigration_manifest", " row ")).toBe(true);
    expect(canSubmitWithoutFile("birth_certificate", "texto")).toBe(false);
    expect(canSubmitWithoutFile("immigration_record", "   ")).toBe(false);
  });

  it("lists the arrival record type in the document selector", () => {
    const html = renderToString(<DocumentIngestPanel knownPeople={[]} />);
    expect(html).toContain("Registro de Arribo / Inmigración (CEMLA)");
  });

  it("shows the rows read and the reason for each row left out", () => {
    const html = renderToString(
      <ArrivalSummary
        rows={["FERREIRO\tMANUEL\t19", "GOMEZ\tJUAN\t30"]}
        reasons={["name 'GOMEZ JUAN' against 'Manuel Ferreiro': similarity 0.30"]}
      />
    );
    expect(html).toContain("Filas leídas");
    expect(html).toContain("FERREIRO");
    expect(html).toContain("GOMEZ");
    expect(html).toContain("similarity 0.30");
  });

  it("shows the page's own warning when only part of the results was copied", () => {
    const html = renderToString(
      <ArrivalSummary rows={["FERREIRO\tMANUEL"]} reasons={[]} warning="read 1 of 12 results" />
    );
    expect(html).toContain("read 1 of 12 results");
  });
});
