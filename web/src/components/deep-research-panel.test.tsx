/** The lead card shows the access method the server derived, and the reason for it.
 *
 * Rendered with `react-dom/server`: the promise is about the markup a researcher reads before
 * opening a link, and that is readable without a browser DOM. */

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ResearchLead } from "../lib/api";
import { LeadCard } from "./deep-research-panel";

function lead(overrides: Partial<ResearchLead> = {}): ResearchLead {
  return {
    source_id: "ar-cemla",
    source_name: "CEMLA",
    country: "AR",
    category: "immigration",
    lead_description: "Buscar arribos",
    search_url: "https://example.org/?apellido=Miron",
    tier: 1,
    priority: 1,
    access_method: "manual",
    access_reason: "no access profile: this source has never been audited",
    ...overrides,
  };
}

describe("LeadCard", () => {
  it("shows the method and the reason", () => {
    const html = renderToString(<LeadCard lead={lead()} />);
    expect(html).toContain("Acceso:");
    expect(html).toContain("manual");
    expect(html).toContain("never been audited");
  });

  it("shows an assisted source as assisted, with its reason", () => {
    const html = renderToString(
      <LeadCard
        lead={lead({
          access_method: "assisted",
          access_reason: "a captcha (image_captcha) has to be solved by the user",
        })}
      />
    );
    expect(html).toContain("assisted");
    expect(html).toContain("captcha");
  });

  it("names manual when the server sent no method", () => {
    const html = renderToString(
      <LeadCard lead={lead({ access_method: undefined, access_reason: undefined })} />
    );
    expect(html).toContain("manual");
  });

  it("still opens the search", () => {
    const html = renderToString(<LeadCard lead={lead()} />);
    expect(html).toContain("https://example.org/?apellido=Miron");
  });
});
