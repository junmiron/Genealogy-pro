import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { IdentityQueue } from "./identity-queue";

describe("identity review first paint", () => {
  const html = renderToString(<IdentityQueue />);

  it("states confirmation does not merge people", () => {
    expect(html).toContain("no fusiona ni elimina personas");
  });

  it("does not offer a decision before a candidate is loaded", () => {
    expect(html).not.toContain("Confirmar coincidencia");
    expect(html).not.toContain("Rechazar coincidencia");
  });
});
