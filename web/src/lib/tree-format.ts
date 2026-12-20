/** How a tree line is said out loud (Task 1.13; SPEC §4, §13).

Every string here comes from the server's own band and witness numbers. The rule the tests enforce
is the one the browser must never break: a band is a word, never a percentage, and a line the
evidence does not support is named as unsupported rather than quietly left out.
*/

import { PersonPage, TreeLink, TreeNode, UnprovenLink } from "../lib/api";
import { translate, type Locale, type MessageKey } from "./i18n";

const BAND_KEYS: Record<string, MessageKey> = {
  PROVEN: "band.proven",
  HIGHLY_LIKELY: "band.highlyLikely",
  PROBABLE: "band.probable",
  POSSIBLE: "band.possible",
  UNKNOWN: "band.unknown",
};

export function bandWords(band: string | null, locale: Locale = "en"): string {
  if (band === null) return translate(locale, "band.unknown");
  const key = BAND_KEYS[band.toUpperCase()];
  if (key) return translate(locale, key);
  return band.toLowerCase().replace("_", " ");
}

export function witnessWords(count: number, locale: Locale = "en"): string {
  if (count === 0) return translate(locale, "witness.none");
  if (count === 1) return translate(locale, "witness.one");
  return translate(locale, "witness.many", { count });
}

const RELATION_KEYS: Record<string, MessageKey> = {
  self: "relation.self",
  spouse: "relation.spouse",
  parent: "relation.parent",
  child: "relation.child",
  sibling: "relation.sibling",
  grandparent: "relation.grandparent",
  grandchild: "relation.grandchild",
  "aunt/uncle": "relation.aunt/uncle",
  "niece/nephew": "relation.niece/nephew",
  cousin: "relation.cousin",
  "child's spouse": "relation.child's spouse",
  "parent-in-law": "relation.parent-in-law",
  "grandchild's spouse": "relation.grandchild's spouse",
};

export function relationLabel(
  relation: string | null | undefined,
  locale: Locale = "es"
): string {
  if (!relation) return "";
  const key = relation.toLowerCase().trim();
  if (key.startsWith("collateral relative")) return translate(locale, "relation.collateral");
  const catalogKey = RELATION_KEYS[key];
  return catalogKey ? translate(locale, catalogKey) : relation;
}

/** A compact group used for card accent colours: never adjudicates, only reads the server relation. */
export function relationGroup(relation: string | null | undefined): string {
  const key = (relation ?? "").toLowerCase().trim();
  if (key === "self") return "self";
  if (key === "spouse" || key.endsWith("spouse") || key.includes("in-law")) return "spouse";
  if (key === "parent" || key === "grandparent" || key === "aunt/uncle" || key === "parent-in-law") {
    return "parent";
  }
  if (key === "child" || key === "grandchild" || key === "niece/nephew") return "child";
  return "collateral";
}

/** Person ids to display names, so an edge can be read without opening another page. */
export function labelsOf(nodes: TreeNode[]): Record<string, string> {
  return Object.fromEntries(nodes.map((node) => [node.person_id, node.label]));
}

/** One drawn edge: which two people, how firm the line is, how many documents stand behind it.
 * The count is the number of extracts, never a proof score (SPEC §4). */
export function edgeLabel(
  link: TreeLink,
  labels: Record<string, string>,
  locale: Locale = "en"
): string {
  const child = labels[link.child_id] ?? link.child_id;
  const parent = labels[link.parent_id] ?? link.parent_id;
  const dashed = link.dashed ? translate(locale, "tree.edge.dashedSuffix") : "";
  return translate(locale, "tree.edge.line", {
    child,
    parent,
    band: bandWords(link.band, locale),
    witness: witnessWords(link.evidence_count, locale),
    dashed,
  });
}

/** A gap in the words SPEC §4 requires: the claim exists, the evidence does not support it, and
 * the reader is told why. */
export function gapLabel(gap: UnprovenLink, locale: Locale = "en"): string {
  const scoring =
    gap.score === null
      ? translate(locale, "tree.gap.neverScored")
      : translate(locale, "tree.gap.scored", {
          score: gap.score,
          band: bandWords(gap.band, locale),
        });
  return translate(locale, "tree.gap.line", {
    child: gap.child_label,
    parent: gap.parent_label,
    detail: gap.detail,
    scoring,
  });
}

/** Competing parentage, grouped per child: the browser lists who is fighting for which position
 * and states each reason once, so three claims for two slots do not print the same sentence three
 * times. Grouping is presentation only — no candidate is dropped or ranked here (SPEC §4). */
// A person id sitting inside a caveat that projection generated from claim rows.
const PERSON_ID = /PER-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/g;

function humanize(reason: string, labels: Record<string, string>): string {
  // Projection writes reasons with ids because ids are all two claims share. A researcher reading
  // a caveat should read names. A person the tree never drew keeps the id: the read has no name
  // for them, and supplying one would be inventing a value (SPEC §4).
  return reason.replace(PERSON_ID, (id) => labels[id] ?? id);
}

export function contestedLines(
  tree: PersonPage["tree"],
  labels: Record<string, string>
): string[] {
  const contested = tree.links.filter((link) => link.conflict_reasons.length > 0);
  const byChild = new Map<string, { parents: string[]; reasons: string[] }>();

  for (const link of contested) {
    const entry = byChild.get(link.child_id) ?? { parents: [], reasons: [] };
    entry.parents.push(labels[link.parent_id] ?? link.parent_id);
    for (const reason of link.conflict_reasons) {
      const readable = humanize(reason, labels);
      if (!entry.reasons.includes(readable)) entry.reasons.push(readable);
    }
    byChild.set(link.child_id, entry);
  }

  return [...byChild.entries()].map(
    ([child, { parents, reasons }]) =>
      `${labels[child] ?? child}: ${parents.join(", ")} — ${reasons.join("; ")}`
  );
}

const EVENT_KEYS: Record<string, MessageKey> = {
  parent_child: "event.parent_child",
  marriage: "event.marriage",
  birth: "event.birth",
  death: "event.death",
  occupation: "event.occupation",
  residence: "event.residence",
  migration: "event.migration",
  identity_match: "event.identity_match",
  name_variant: "event.name_variant",
};

/** A claim type in the words a researcher reads, not the column name it is stored under. */
export function eventWords(event: string, locale: Locale = "en"): string {
  const key = EVENT_KEYS[event];
  return key ? translate(locale, key) : event;
}

export function timelineLabel(
  entry: {
    event: string;
    as_written: string;
    value: string | null;
    anchor_year: number | null;
    band: string | null;
    evidence_count: number;
  },
  locale: Locale = "en"
): string {
  // An undated conclusion still says something ("birth", or "living in Buenos Aires"). Rendering
  // only the date field would leave a blank where a claim is, which is the same silent drop
  // SPEC §4 forbids. The event type is the last thing left, and it is real.
  const wording =
    entry.as_written !== "" ? entry.as_written : (entry.value ?? eventWords(entry.event, locale));
  // A date the grammar could not anchor ("some time before the war") is on the line but has no year
  // to sort by. Saying so keeps the ordering honest instead of letting the phrase read as a year.
  const anchor = entry.anchor_year === null ? translate(locale, "timeline.noYearAnchor") : "";
  return translate(locale, "timeline.label", {
    wording,
    band: bandWords(entry.band, locale),
    witness: witnessWords(entry.evidence_count, locale),
    anchor,
  });
}

/** Who this page is about, in the words a researcher reads rather than the id they typed.

Years are only printed when they exist. An unknown year is named as unknown — printing a blank
would read as "no year was recorded on any record", which is a claim the data never makes (SPEC §4).
*/
export function identityLine(
  person: {
    birth_year: number | null;
    death_year: number | null;
    sex: string | null;
  },
  locale: Locale = "en"
): string {
  if (person.birth_year === null && person.death_year === null) {
    return translate(locale, "tree.identity.noYears");
  }
  const born =
    person.birth_year === null
      ? translate(locale, "tree.identity.bornUnknown")
      : translate(locale, "tree.identity.born", { year: person.birth_year });
  const died =
    person.death_year === null
      ? translate(locale, "tree.identity.diedUnknown")
      : translate(locale, "tree.identity.died", { year: person.death_year });
  const sex =
    person.sex === null
      ? translate(locale, "tree.identity.sexUnknown")
      : translate(locale, "tree.identity.sex", { sex: person.sex });
  return translate(locale, "tree.identity.line", { born, died, sex });
}

export function truncationNote(tree: PersonPage["tree"], locale: Locale = "en"): string {
  return translate(locale, "tree.truncated", {
    discovered: tree.discovered_nodes,
    drawn: tree.nodes.length,
    omitted: tree.omitted_nodes,
  });
}
