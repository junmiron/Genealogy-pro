/** The route table in docs/ui.md and the route table in routes.ts must not drift apart. */

import { describe, expect, it } from "vitest";

import doc from "../../../docs/ui.md?raw";
import { DESTINATIONS, DESTINATION_ORDER, formatRoute, parseRoute } from "./routes";

const documented = [...doc.matchAll(/`(#\/[^`]+)`/g)].map((match) => match[1]);

describe("docs/ui.md routes", () => {
  it("documents every route the router knows", () => {
    for (const destination of DESTINATION_ORDER) {
      for (const section of DESTINATIONS[destination].sections) {
        expect(documented, `${destination}/${section}`).toContain(`#/${destination}/${section}`);
      }
    }
    expect(documented).toContain("#/person/:id");
    expect(documented).toContain("#/claim/:id");
  });

  it("documents no route the router cannot parse", () => {
    for (const hash of documented) {
      if (hash.includes(":")) continue;
      expect(formatRoute(parseRoute(hash)), hash).toBe(hash);
    }
  });

  it("parses the person and claim deep links", () => {
    expect(formatRoute(parseRoute("#/person/PER-1"))).toBe("#/person/PER-1");
    expect(formatRoute(parseRoute("#/claim/CLM-9"))).toBe("#/claim/CLM-9");
  });
});
