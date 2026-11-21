/** How a tree line is said out loud (Task 1.13; SPEC §4, §13).

Every string here comes from the server's own band and witness numbers. The rule the tests enforce
is the one the browser must never break: a band is a word, never a percentage, and a line the
evidence does not support is named as unsupported rather than quietly left out.
*/

import { PersonPage, TreeLink, TreeNode, UnprovenLink } from "../lib/api";

export const BAND_WORDS: Record<string, string> = {
  PROVEN: "proven",
  HIGHLY_LIKELY: "highly likely",
  PROBABLE: "probable",
  POSSIBLE: "possible",
  UNKNOWN: "no band yet",
};

export function bandWords(band: string | null): string {
  if (band === null) return "no band yet";
  return BAND_WORDS[band] ?? band.toLowerCase().replace("_", " ");
}

export function witnessWords(count: number): string {
  if (count === 0) return "no document behind it yet";
  if (count === 1) return "1 document behind it";
  return `${count} documents behind it`;
}

export function relationLabel(relation: string | null | undefined): string {
  if (!relation) return "";
  const key = relation.toLowerCase().trim();
  switch (key) {
    case "self":
      return "Principal / Self";
    case "spouse":
      return "Cónyuge / Pareja";
    case "parent":
      return "Padre / Madre";
    case "child":
      return "Hijo / Hija";
    case "sibling":
      return "Hermano / Hermana";
    case "grandparent":
      return "Abuelo / Abuela";
    case "grandchild":
      return "Nieto / Nieta";
    case "aunt/uncle":
      return "Tío / Tía";
    case "niece/nephew":
      return "Sobrino / Sobrina";
    case "cousin":
      return "Primo / Prima";
    case "child's spouse":
      return "Yerno / Nuera";
    case "parent-in-law":
      return "Suegro / Suegra";
    case "grandchild's spouse":
      return "Cónyuge de nieto/a";
    default:
      return relation;
  }
}

/** Person ids to display names, so an edge can be read without opening another page. */
export function labelsOf(nodes: TreeNode[]): Record<string, string> {
  return Object.fromEntries(nodes.map((node) => [node.person_id, node.label]));
}

/** One drawn edge: which two people, how firm the line is, how many documents stand behind it.
 * The count is the number of extracts, never a proof score (SPEC §4). */
export function edgeLabel(link: TreeLink, labels: Record<string, string>): string {
  const child = labels[link.child_id] ?? link.child_id;
  const parent = labels[link.parent_id] ?? link.parent_id;
  const dashed = link.dashed ? " (dashed — drawn only because you asked)" : "";
  return `${child} ← ${parent}: ${bandWords(link.band)}, ${witnessWords(link.evidence_count)}${dashed}`;
}

/** A gap in the words SPEC §4 requires: the claim exists, the evidence does not support it, and
 * the reader is told why. */
export function gapLabel(gap: UnprovenLink): string {
  const scoring =
    gap.score === null ? "never scored" : `scored ${gap.score}, band ${bandWords(gap.band)}`;
  return `${gap.child_label} ← ${gap.parent_label}: ${gap.detail} (${scoring})`;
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

const EVENT_WORDS: Record<string, string> = {
  parent_child: "parentage",
  marriage: "marriage",
  birth: "birth",
  death: "death",
  occupation: "occupation",
  residence: "residence",
  migration: "migration",
  identity_match: "identity match",
  name_variant: "name variant",
};

/** A claim type in the words a researcher reads, not the column name it is stored under. */
export function eventWords(event: string): string {
  return EVENT_WORDS[event] ?? event;
}

export function timelineLabel(entry: {
  event: string;
  as_written: string;
  value: string | null;
  anchor_year: number | null;
  band: string | null;
  evidence_count: number;
}): string {
  // An undated conclusion still says something ("birth", or "living in Buenos Aires"). Rendering
  // only the date field would leave a blank where a claim is, which is the same silent drop
  // SPEC §4 forbids. The event type is the last thing left, and it is real.
  const wording = entry.as_written !== "" ? entry.as_written : (entry.value ?? eventWords(entry.event));
  // A date the grammar could not anchor ("some time before the war") is on the line but has no year
  // to sort by. Saying so keeps the ordering honest instead of letting the phrase read as a year.
  const anchor = entry.anchor_year === null ? ", no year to anchor to" : "";
  return `${wording} — ${bandWords(entry.band)}, ${witnessWords(entry.evidence_count)}${anchor}`;
}

/** Who this page is about, in the words a researcher reads rather than the id they typed.

Years are only printed when they exist. An unknown year is named as unknown — printing a blank
would read as "no year was recorded on any record", which is a claim the data never makes (SPEC §4).
*/
export function identityLine(person: {
  birth_year: number | null;
  death_year: number | null;
  sex: string | null;
}): string {
  if (person.birth_year === null && person.death_year === null) {
    return "no birth or death year on any record yet";
  }
  const born = person.birth_year === null ? "birth year unknown" : `born ${person.birth_year}`;
  const died = person.death_year === null ? "death year unknown" : `died ${person.death_year}`;
  const sex = person.sex === null ? "sex not recorded" : `sex: ${person.sex}`;
  return `${born}, ${died}, ${sex}`;
}

export function truncationNote(tree: PersonPage["tree"]): string {
  return `truncated: ${tree.discovered_nodes} people reached, ${tree.nodes.length} drawn; ${
    tree.omitted_nodes
  } not shown`;
}
