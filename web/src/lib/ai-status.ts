/** Wording for the model-server panel (Task 1.22; SPEC §6 §1, §10, §14 acceptance 7).

Pure functions, no DOM: the promise being tested is about the words, and words can be asserted
without a browser (SPEC §11, and the same pattern the queue, chain and coverage panels use).

Two rules the functions enforce:
* A capability is named only when the probe demonstrated it. SPEC §6 §1 forbids claiming a
  capability the server never reported — "supports vision" is a claim about a model, and the only
  evidence we have is that it answered something it had to look at.
* No percentage. SPEC §10 bars presenting a score as a probability, and an availability ratio would
  be the same number dressed as a promise.
*/

import type { AiModel, AiStatus } from "./api";

/** What the panel calls the server, in one line, without inferring anything it did not measure. */
export function serverLine(status: AiStatus): string {
  if (!status.available) {
    const reason = status.reason ?? "the server did not answer";
    return `Model server ${status.backend} at ${status.base_url}: not reachable (${reason})`;
  }
  const models = status.models.length;
  const plural = models === 1 ? "model" : "models";
  return `Model server ${status.backend} at ${status.base_url}: reachable, ${models} ${plural} reported`;
}

/** One model, and only the capabilities the probe proved. */
export function modelLine(model: AiModel): string {
  const proven: string[] = [];
  if (model.vision) proven.push("vision");
  if (model.embeddings) proven.push("embeddings");
  const capability = proven.length > 0 ? proven.join(", ") : "text only";
  const context = model.context_length === null ? "context not reported" : `${model.context_length} tokens`;
  const state = model.loaded ? "loaded" : "not loaded";
  return `${model.model_id}: ${state}, ${capability}, ${context}`;
}

/** The affordances that are off, named rather than hidden (SPEC §14 acceptance 7). */
export function offLine(status: AiStatus): string {
  if (status.off.length === 0) return "Nothing AI-assisted is off.";
  return `Off: ${status.off.join(", ")}`;
}

/** What the researcher can do about it, if the report offers anything. */
export function guidanceLine(status: AiStatus): string {
  return status.guidance ?? "";
}

/** A note the probe wants the researcher to see — a capability that was refused, a field that
 * disagrees with what the model actually did. */
export function noteLine(status: AiStatus): string {
  return status.note ?? "";
}
