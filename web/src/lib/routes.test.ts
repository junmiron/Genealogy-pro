/** Tests for the route table: parse, format, and the push/replace contract. */

import { describe, expect, it, vi } from "vitest";

import { applyRoute, destinationOf, DESTINATIONS, formatRoute, parseRoute } from "./routes";
import { DEFAULT_ROUTE, type Route } from "./workspace-store";

describe("parseRoute", () => {
  it("falls back to the default for an empty or unknown hash", () => {
    expect(parseRoute("")).toEqual(DEFAULT_ROUTE);
    expect(parseRoute("#")).toEqual(DEFAULT_ROUTE);
    expect(parseRoute("#/nope/nothing")).toEqual(DEFAULT_ROUTE);
  });

  it("reads a destination and section", () => {
    expect(parseRoute("#/decisiones/review")).toEqual({
      kind: "section",
      destination: "decisiones",
      section: "review",
    });
  });

  it("falls back to the destination's first section for an unknown section", () => {
    expect(parseRoute("#/estado/unknown")).toEqual({
      kind: "section",
      destination: "estado",
      section: "ai-status",
    });
  });

  it("reads person and claim routes, decoding ids", () => {
    expect(parseRoute("#/person/PER-1")).toEqual({ kind: "person", personId: "PER-1" });
    expect(parseRoute("#/claim/CLM%201")).toEqual({ kind: "claim", claimId: "CLM 1" });
  });

  it("keeps a person route with no id as the search form", () => {
    expect(parseRoute("#/person")).toEqual({ kind: "person", personId: "" });
  });
});

describe("formatRoute", () => {
  it("round-trips every section of the table", () => {
    for (const destination of Object.keys(DESTINATIONS) as (keyof typeof DESTINATIONS)[]) {
      for (const section of DESTINATIONS[destination].sections) {
        const route: Route = { kind: "section", destination, section };
        expect(parseRoute(formatRoute(route))).toEqual(route);
      }
    }
  });

  it("formats person and claim routes", () => {
    expect(formatRoute({ kind: "person", personId: "PER 1" })).toBe("#/person/PER%201");
    expect(formatRoute({ kind: "claim", claimId: "CLM-1" })).toBe("#/claim/CLM-1");
  });
});

describe("destinationOf", () => {
  it("maps a section to its destination", () => {
    expect(destinationOf("world-map")).toBe("arbol");
    expect(destinationOf("review")).toBe("decisiones");
    expect(destinationOf("dashboard")).toBe("estado");
  });
});

describe("applyRoute", () => {
  it("pushes by default and replaces for context updates", () => {
    const history = { pushState: vi.fn(), replaceState: vi.fn() };
    const route: Route = { kind: "person", personId: "PER-1" };

    expect(applyRoute(history, route)).toBe("#/person/PER-1");
    expect(history.pushState).toHaveBeenCalledTimes(1);
    expect(history.replaceState).not.toHaveBeenCalled();

    applyRoute(history, route, true);
    expect(history.replaceState).toHaveBeenCalledTimes(1);
  });
});
