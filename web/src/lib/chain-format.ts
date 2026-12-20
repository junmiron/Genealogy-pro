/** How a provenance chain is said out loud (Task 1.14; SPEC §1 story 5, §4, §5).

Every sentence here is built from what the server already returned. The panel below renders these
strings and decides nothing: the verdict, the failed gate conditions and the missing legs are the
server's words, and the only thing this file does is put them in the order a researcher reads them.
No line here may print a percentage - SPEC §5 forbids it, and the tests enforce it.
*/

import type { Chain } from "../lib/api";
import { translate, type Locale } from "./i18n";

function tr(locale: Locale, key: Parameters<typeof translate>[1], params?: Record<string, string | number>): string {
  return translate(locale, key, params);
}

function verdictWord(verdict: string, locale: Locale): string {
  if (verdict === "proven") return tr(locale, "chain.verdict.proven");
  if (verdict === "not proven") return tr(locale, "chain.verdict.notProven");
  return verdict;
}

export function verdictLine(chain: Chain, locale: Locale = "en"): string {
  const trail =
    chain.integrity.length === 0
      ? tr(locale, "chain.format.auditIntact")
      : tr(
          locale,
          chain.integrity.length === 1
            ? "chain.format.auditBrokenOne"
            : "chain.format.auditBrokenMany",
          { count: chain.integrity.length }
        );
  return tr(locale, "chain.format.verdictLine", {
    subject: chain.subject_label ?? chain.subject_person_id,
    verdict: verdictWord(chain.verdict, locale),
    trail,
  });
}

export function conditionLines(chain: Chain, locale: Locale = "en"): string[] {
  if (chain.failed_conditions.length === 0) return [tr(locale, "chain.format.conditionsPass")];
  return chain.failed_conditions;
}

export function gapLines(chain: Chain, locale: Locale = "en"): string[] {
  if (chain.gaps.length === 0) return [tr(locale, "chain.format.gapsNone")];
  return chain.gaps;
}

export function witnessLine(
  witness: Chain["witnesses"][number],
  locale: Locale | number = "en"
): string {
  const loc: Locale = typeof locale === "string" ? locale : "en";
  const quote =
    witness.extracted_text === "" ? tr(loc, "chain.format.noQuote") : `"${witness.extracted_text}"`;
  const confidence =
    witness.confidence === null ? tr(loc, "chain.format.noConfidence") : `${witness.confidence}`;
  const repository = witness.repository_reference ?? tr(loc, "chain.format.noRepository");
  const record = witness.record_date ?? tr(loc, "chain.format.notStated");
  const seen = witness.retrieved_at.slice(0, 10) || tr(loc, "chain.format.notRecorded");
  const originals =
    witness.root_original_labels.length === 0
      ? tr(loc, "chain.format.noOriginal")
      : witness.root_original_labels.join(", ");
  return tr(loc, "chain.format.witnessLine", {
    quote,
    confidence,
    source: witness.source_title,
    tier: witness.tier,
    citation: witness.citation,
    repository,
    record,
    seen,
    originals,
  });
}

export function mediaLine(
  media: Chain["media"][number],
  locale: Locale | number = "en"
): string {
  const loc: Locale = typeof locale === "string" ? locale : "en";
  const where = media.locator === "" ? tr(loc, "chain.format.noFile") : media.locator;
  const bytes =
    media.sha256 === null
      ? tr(loc, "chain.format.bytesNotFetched")
      : tr(loc, "chain.format.sha256", { hash: media.sha256.slice(0, 12) });
  const captured =
    media.captured_at === null
      ? tr(loc, "chain.format.captureNotRecorded")
      : media.captured_at.slice(0, 10);
  const tail =
    media.segments.length === 0
      ? tr(loc, "chain.format.noTranscription")
      : tr(loc, "chain.format.transcribed", {
          lines: media.segments
            .map((segment) =>
              tr(loc, "chain.format.segment", {
                text: segment.text,
                confidence: segment.confidence,
              })
            )
            .join("; "),
        });
  return tr(loc, "chain.format.mediaLine", {
    where,
    role: media.role,
    bytes,
    captured,
    tail,
  });
}

export function conflictLine(
  conflict: Chain["conflicts"][number],
  locale: Locale | number = "en"
): string {
  const loc: Locale = typeof locale === "string" ? locale : "en";
  const state = conflict.resolved
    ? tr(loc, "chain.format.settled", { outcome: conflict.outcome ?? "" })
    : tr(loc, "chain.format.open");
  return tr(loc, "chain.format.conflictLine", {
    field: conflict.field_name,
    explanation: conflict.explanation,
    state,
    sides: tr(loc, "chain.format.sides", {
      sides: conflict.sides.map((side) => `"${side}"`).join(" vs "),
    }),
  });
}

export function calculationLines(chain: Chain, locale: Locale = "en"): string[] {
  if (chain.calculation.length === 0) return [tr(locale, "chain.format.noCalculation")];
  const total =
    chain.score === null
      ? tr(locale, "chain.format.unscored")
      : tr(locale, "chain.format.scorePoints", { score: chain.score });
  const pack =
    chain.policy_version === null
      ? tr(locale, "chain.format.packUnknown")
      : tr(locale, "chain.format.packVersion", { version: chain.policy_version });
  const parts = chain.calculation.map((component) => {
    const points = Math.round(component.value * component.weight);
    const name = component.component.replace(/_/g, " ");
    return tr(locale, "chain.format.componentPoints", {
      name,
      points,
      weight: component.weight,
    });
  });
  return [tr(locale, "chain.format.totalLine", { total, pack }), ...parts];
}

export function trailLines(chain: Chain, locale: Locale = "en"): string[] {
  if (chain.trail.length === 0) return [tr(locale, "chain.format.noTrail")];
  return chain.trail.map((step) => {
    const reason = step.reason === "" ? tr(locale, "chain.format.noReason") : step.reason;
    return tr(locale, "chain.format.trailStep", {
      date: step.at.slice(0, 10),
      action: step.action,
      actor: step.actor,
      reason,
    });
  });
}
