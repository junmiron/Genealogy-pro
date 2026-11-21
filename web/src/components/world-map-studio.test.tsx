import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WorldMapStudio } from "./world-map-studio";

describe("WorldMapStudio", () => {
  it("renders the world migration map studio and controls", () => {
    const knownPeople = [
      { id: "PER-001", label: "Stanislaw Lubieniecki (1884-1955)" },
      { id: "PER-002", label: "Arnoldo Mirón (1884-1952)" },
    ];

    const html = renderToString(<WorldMapStudio knownPeople={knownPeople} />);

    expect(html).toContain("Mapa Mundial de Migraciones y Linajes");
    expect(html).toContain("Stanislaw Lubieniecki");
    expect(html).toContain("Arnoldo Mirón");
    expect(html).toContain("Nacimientos");
    expect(html).toContain("Migraciones");
    expect(html).toContain("world-map-svg");
  });
});
