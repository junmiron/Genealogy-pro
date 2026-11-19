import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ArchiveDiscovery } from "./archive-discovery";

describe("archive discovery first paint", () => {
  const html = renderToString(<ArchiveDiscovery />);

  it("provides a name search and does not invent results", () => {
    expect(html).toContain("Archive discovery");
    expect(html).toContain("Search archives");
    expect(html).not.toContain("Open source record");
  });
});
