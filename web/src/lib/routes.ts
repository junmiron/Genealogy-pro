/** The route table: one source of truth for the URL, the navigation groups and the mounted section.
 *
 * The hash is the state contract (`#/<destination>/<section>`, `#/person/:id`, `#/claim/:id`).
 * Parsing is total: an unknown hash falls back to the default instead of rendering nothing.
 */

import { DEFAULT_ROUTE, type Destination, type Route } from "./workspace-store";
import type { MessageKey } from "./i18n";

export interface DestinationMeta {
  label: MessageKey;
  sections: readonly string[];
}

export const DESTINATIONS: Record<Destination, DestinationMeta> = {
  arbol: { label: "nav.destination.arbol", sections: ["tree", "timeline", "world-map"] },
  investigacion: {
    label: "nav.destination.investigacion",
    sections: ["deep-research", "research", "sources", "discovery"],
  },
  documentos: { label: "nav.destination.documentos", sections: ["ingest"] },
  decisiones: { label: "nav.destination.decisiones", sections: ["review", "coherence"] },
  estado: { label: "nav.destination.estado", sections: ["ai-status", "dashboard"] },
};

export const DESTINATION_ORDER: readonly Destination[] = [
  "arbol",
  "investigacion",
  "documentos",
  "decisiones",
  "estado",
];

export function destinationOf(section: string): Destination {
  for (const destination of DESTINATION_ORDER) {
    if (DESTINATIONS[destination].sections.includes(section)) return destination;
  }
  return "arbol";
}

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, "").replace(/\/+$/, "");
  if (path === "") return DEFAULT_ROUTE;
  const [head, second] = path.split("/");
  if (head === "person") {
    return { kind: "person", personId: second ? decodeURIComponent(second) : "" };
  }
  if (head === "claim" && second) {
    return { kind: "claim", claimId: decodeURIComponent(second) };
  }
  const destination = head as Destination;
  const meta = DESTINATIONS[destination];
  if (!meta) return DEFAULT_ROUTE;
  const section = second && meta.sections.includes(second) ? second : meta.sections[0];
  return { kind: "section", destination, section };
}

export function formatRoute(route: Route): string {
  switch (route.kind) {
    case "section":
      return `#/${route.destination}/${route.section}`;
    case "person":
      return route.personId === ""
        ? "#/person"
        : `#/person/${encodeURIComponent(route.personId)}`;
    case "claim":
      return `#/claim/${encodeURIComponent(route.claimId)}`;
  }
}

export interface HistoryLike {
  pushState(data: unknown, unused: string, url?: string | null): void;
  replaceState(data: unknown, unused: string, url?: string | null): void;
}

/** Writes the route to the URL: push for navigation, replace for context updates. */
export function applyRoute(history: HistoryLike, route: Route, replace = false): string {
  const url = formatRoute(route);
  if (replace) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
  return url;
}
