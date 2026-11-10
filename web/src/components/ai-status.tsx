/** The model-server panel (Task 1.22; SPEC §6 §1 "surfaced in Settings", §14 acceptance 7).

It reports what the probe demonstrated and names what is off. It has no controls: transcription and
drafting are CLI commands in M1, and SPEC §14 acceptance 7 asks that an unavailable affordance be
*visibly disabled* rather than a button that errors when pressed. A panel that renders a disabled
button for a feature the app does not yet have would be a control the researcher cannot use, which
is a worse signal than a sentence that says so.

Every line comes from :module:`genealogy_pro.web.src.lib.ai-status`; the panel decides nothing.
*/

import type { AiStatus } from "../lib/api";
import { guidanceLine, modelLine, noteLine, offLine, serverLine } from "../lib/ai-status";

export function AiStatusPanel({ status }: { status: AiStatus | null }) {
  if (status === null) {
    return (
      <section className="ai-status">
        <h2>Model server</h2>
        <p>Not asked yet — run `gpro ai preflight` to see what the server can do.</p>
      </section>
    );
  }

  return (
    <section className="ai-status">
      <h2>Model server</h2>
      <p className="ai-status-server">{serverLine(status)}</p>

      {status.models.length > 0 && (
        <ul className="ai-status-models">
          {status.models.map((model) => (
            <li key={model.model_id}>{modelLine(model)}</li>
          ))}
        </ul>
      )}

      <p className="ai-status-off">{offLine(status)}</p>

      {noteLine(status) !== "" && <p className="ai-status-note">{noteLine(status)}</p>}
      {guidanceLine(status) !== "" && <p className="ai-status-guidance">{guidanceLine(status)}</p>}
      {status.cached && <p className="ai-status-cached">cached probe</p>}
    </section>
  );
}
