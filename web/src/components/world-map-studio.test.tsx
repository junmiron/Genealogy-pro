import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WorldMapStudio } from "./world-map-studio";

describe("WorldMapStudio", () => {
  it("renders the map with the shell's person context and no second person selector", () => {
    const html = renderToString(<WorldMapStudio personId="PER-001" />);

    expect(html).toContain("Mapa Mundial de Migraciones y Linajes");
    expect(html).toContain("PER-001");
    expect(html).toContain("Nacimientos");
    expect(html).toContain("Migraciones");
    expect(html).toContain("world-map-svg");
    expect(html).not.toContain("map-person-select");
  });
});
