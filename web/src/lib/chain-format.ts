/** How a provenance chain is said out loud (Task 1.14; SPEC §1 story 5, §4, §5).

Every sentence here is built from what the server already returned. The panel below renders these
strings and decides nothing: the verdict, the failed gate conditions and the missing legs are the
server's words, and the only thing this file does is put them in the order a researcher reads them.
No line here may print a percentage — SPEC §5 forbids it, and the tests enforce it.
*/

import type { Chain } from "../lib/api";

export function verdictLine(chain: Chain): string {
  const trail = chain.integrity.length === 0
    ? "audit trail intact"
    : `audit trail BROKEN (${chain.integrity.length} link${chain.integrity.length === 1 ? "" : "s"})`;
  return `${chain.subject_label ?? chain.subject_person_id}: ${chain.verdict} — ${trail}`;
}

export function conditionLines(chain: Chain): string[] {
  if (chain.failed_conditions.length === 0) return ["every SPEC §5 condition passes"];
  return chain.failed_conditions;
}

export function gapLines(chain: Chain): string[] {
  if (chain.gaps.length === 0) return ["nothing missing: every leg of the chain is present"];
  return chain.gaps;
}

export function witnessLine(witness: Chain["witnesses"][number]): string {
  const quote = witness.extracted_text === "" ? "no text quoted" : `"${witness.extracted_text}"`;
  const confidence = witness.confidence === null ? "no confidence stated" : `${witness.confidence}`;
  const repository = witness.repository_reference ?? "no repository named";
  const record = witness.record_date ?? "not stated";
  const seen = witness.retrieved_at.slice(0, 10) || "not recorded";
  const originals =
    witness.root_original_labels.length === 0
      ? "no original named"
      : witness.root_original_labels.join(", ");
  return `${quote} (${confidence}) — ${witness.source_title} [${witness.tier}], cited as ${
    witness.citation
  }, held at ${repository}, record date ${record}, seen ${seen}, descends from ${originals}`;
}

export function mediaLine(media: Chain["media"][number]): string {
  const where = media.locator === "" ? "no file named" : media.locator;
  const bytes = media.sha256 === null ? "bytes not fetched yet" : `sha256 ${media.sha256.slice(0, 12)}`;
  const captured = media.captured_at === null ? "capture date not recorded" : media.captured_at.slice(0, 10);
  if (media.segments.length === 0) return `${where} (${media.role}) — ${bytes}, ${captured}, no transcription`;
  const lines = media.segments
    .map((segment) => `"${segment.text}" (${segment.confidence})`)
    .join("; ");
  return `${where} (${media.role}) — ${bytes}, ${captured}, transcribed: ${lines}`;
}

export function conflictLine(conflict: Chain["conflicts"][number]): string {
  const state = conflict.resolved ? `settled (${conflict.outcome})` : "open";
  return `${conflict.field_name}: ${conflict.explanation} — ${state}; sides: ${
    conflict.sides.map((side) => `"${side}"`).join(" vs ")
  }`;
}

export function calculationLines(chain: Chain): string[] {
  if (chain.calculation.length === 0) return ["no calculation stored, so the total has no parts"];
  const total = chain.score === null ? "unscored" : `${chain.score} of 100 points`;
  const pack = chain.policy_version === null ? "pack version unknown" : `pack v${chain.policy_version}`;
  const parts = chain.calculation.map((component) => {
    const points = Math.round(component.value * component.weight);
    const name = component.component.replace(/_/g, " ");
    return `${name}: ${points} of ${component.weight} points`;
  });
  return [`total ${total} (${pack})`, ...parts];
}

export function trailLines(chain: Chain): string[] {
  if (chain.trail.length === 0) return ["no audit entries recorded for this conclusion"];
  return chain.trail.map((step) => {
    const reason = step.reason === "" ? "no reason recorded" : step.reason;
    return `${step.at.slice(0, 10)} ${step.action} by ${step.actor}: ${reason}`;
  });
}
