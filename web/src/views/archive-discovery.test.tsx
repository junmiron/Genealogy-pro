import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ArchiveDiscovery } from "./archive-discovery";

describe("archive discovery first paint", () => {
  const html = renderToString(<ArchiveDiscovery />);

  it("provides a name search and does not invent results", () => {
    expect(html).toContain("Descubrimiento en archivos");
    expect(html).toContain("Buscar en archivos");
    expect(html).not.toContain("Abrir registro de la fuente");
  });
});
