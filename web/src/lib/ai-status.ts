/** Wording for the model-server panel (Task 1.22; SPEC §6 §1, §10, §14 acceptance 7).

Pure functions, no DOM: the promise being tested is about the words, and words can be asserted
without a browser (SPEC §11, and the same pattern the queue, chain and coverage panels use).

Two rules the functions enforce:
* A capability is named only when the probe demonstrated it. SPEC §6 §1 forbids claiming a
  capability the server never reported - "supports vision" is a claim about a model, and the only
  evidence we have is that it answered something it had to look at.
* No percentage. SPEC §10 bars presenting a score as a probability, and an availability ratio would
  be the same number dressed as a promise.
*/

import type { AiModel, AiStatus } from "./api";
import { translate, type Locale } from "./i18n";

/** What the panel calls the server, in one line, without inferring anything it did not measure. */
export function serverLine(status: AiStatus, locale: Locale = "en"): string {
  if (!status.available) {
    const reason = status.reason ?? translate(locale, "ai.format.reasonUnknown");
    return translate(locale, "ai.format.unreachable", {
      backend: status.backend,
      baseUrl: status.base_url,
      reason,
    });
  }
  const models = status.models.length;
  return models === 1
    ? translate(locale, "ai.format.reachableOne", {
        backend: status.backend,
        baseUrl: status.base_url,
      })
    : translate(locale, "ai.format.reachableMany", {
        backend: status.backend,
        baseUrl: status.base_url,
        count: models,
      });
}

/** One model, and only the capabilities the probe proved. */
export function modelLine(model: AiModel, locale: Locale = "en"): string {
  const proven: string[] = [];
  if (model.vision) proven.push(translate(locale, "ai.format.vision"));
  if (model.embeddings) proven.push(translate(locale, "ai.format.embeddings"));
  const capability =
    proven.length > 0 ? proven.join(", ") : translate(locale, "ai.format.textOnly");
  const context =
    model.context_length === null
      ? translate(locale, "ai.format.contextNotReported")
      : translate(locale, "ai.format.tokens", { count: model.context_length });
  const state = model.loaded
    ? translate(locale, "ai.format.loaded")
    : translate(locale, "ai.format.notLoaded");
  return translate(locale, "ai.format.modelLine", {
    id: model.model_id,
    state,
    capability,
    context,
  });
}

/** The affordances that are off, named rather than hidden (SPEC §14 acceptance 7). */
export function offLine(status: AiStatus, locale: Locale = "en"): string {
  if (status.off.length === 0) return translate(locale, "ai.format.nothingOff");
  return translate(locale, "ai.format.off", { list: status.off.join(", ") });
}

/** What the researcher can do about it, if the report offers anything. */
export function guidanceLine(status: AiStatus): string {
  return status.guidance ?? "";
}

/** A note the probe wants the researcher to see - a capability that was refused, a field that
 * disagrees with what the model actually did. */
export function noteLine(status: AiStatus): string {
  return status.note ?? "";
}
