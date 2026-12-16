import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LifeStoryTimeline } from "./life-story-timeline";

describe("LifeStoryTimeline", () => {
  it("renders the biographical timeline with the shell's person context", () => {
    const html = renderToString(<LifeStoryTimeline personId="PER-001" />);

    expect(html).toContain("Línea de Tiempo Biográfica");
    expect(html).toContain("PER-001");
    expect(html).toContain("+ Agregar Hito Vital");
    expect(html).not.toContain("timeline-person-select");
  });
});
