import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LifeStoryTimeline } from "./life-story-timeline";

describe("LifeStoryTimeline", () => {
  it("renders the biographical timeline header and ancestors selector", () => {
    const knownPeople = [
      { id: "PER-001", label: "Arnoldo Mirón (1884-1952)" },
      { id: "PER-002", label: "María Rossi (1890-1965)" },
    ];

    const html = renderToString(
      <LifeStoryTimeline knownPeople={knownPeople} initialPersonId="PER-001" />
    );

    expect(html).toContain("Línea de Tiempo Biográfica");
    expect(html).toContain("Arnoldo Mirón");
    expect(html).toContain("María Rossi");
    expect(html).toContain("+ Agregar Hito Vital");
  });
});
