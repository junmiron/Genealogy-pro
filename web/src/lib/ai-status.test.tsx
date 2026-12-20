/** The model-server panel says what was measured and nothing else (Task 1.21; SPEC §6 §1, §10).

Rendered with `react-dom/server`, as the other panels are: the promise is about wording, and the
wording is checkable from the markup string without a browser or a new dependency (SPEC §11, §12).
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "./i18n";

import { describe, expect, it } from "vitest";

import { AiStatus } from "../lib/api";
import { guidanceLine, modelLine, noteLine, offLine, serverLine } from "../lib/ai-status";
import { AiStatusPanel } from "../components/ai-status";

function status(overrides: Partial<AiStatus> = {}): AiStatus {
  return {
    backend: "strata",
    base_url: "http://127.0.0.1:8080",
    available: true,
    reason: null,
    guidance: null,
    note: null,
    models: [
      { model_id: "q2_0", loaded: true, context_length: 131072, vision: true, embeddings: false },
    ],
    off: ["embedding search"],
    cached: false,
    ...overrides,
  };
}

describe("the server line", () => {
  it("names the backend and the address it asked", () => {
    const line = serverLine(status());
    expect(line).toContain("strata");
    expect(line).toContain("http://127.0.0.1:8080");
    expect(line).toContain("reachable");
  });

  it("says not reachable, with the reason, when the server is down", () => {
    const line = serverLine(
      status({ available: false, reason: "no server answering at http://127.0.0.1:1234", models: [] })
    );
    expect(line).toContain("not reachable");
    expect(line).toContain("no server answering");
  });

  it("does not invent a reason when none was given", () => {
    const line = serverLine(status({ available: false, reason: null, models: [] }));
    expect(line).toContain("the server did not answer");
  });

  it("counts models without claiming one is usable", () => {
    const line = serverLine(status({ models: [] }));
    expect(line).toContain("0 models reported");
  });
});

describe("what a model is said to do", () => {
  it("claims vision only for a model that was made to look at something", () => {
    expect(modelLine({ model_id: "m", loaded: true, context_length: 4096, vision: true, embeddings: false })).toContain(
      "vision"
    );
    expect(modelLine({ model_id: "m", loaded: true, context_length: 4096, vision: false, embeddings: false })).not.toContain(
      "vision"
    );
  });

  it("says context not reported rather than guessing a number", () => {
    expect(
      modelLine({ model_id: "m", loaded: true, context_length: null, vision: false, embeddings: false })
    ).toContain("context not reported");
  });

  it("distinguishes a loaded model from one the server merely lists", () => {
    expect(
      modelLine({ model_id: "m", loaded: false, context_length: null, vision: false, embeddings: false })
    ).toContain("not loaded");
  });
});

describe("the affordances that are off", () => {
  it("names each one instead of hiding it", () => {
    expect(offLine(status())).toContain("embedding search");
  });

  it("says nothing is off when everything was demonstrated", () => {
    expect(offLine(status({ off: [] }))).toContain("Nothing AI-assisted is off");
  });

  it("carries the guidance only when the report has guidance", () => {
    expect(guidanceLine(status())).toBe("");
    expect(guidanceLine(status({ guidance: "load a model in the server first" }))).toBe(
      "load a model in the server first"
    );
  });

  it("carries a probe note when the probe has one", () => {
    expect(noteLine(status({ note: "embeddings refused: no route for /v1/embeddings" }))).toContain(
      "no route for /v1/embeddings"
    );
  });
});

describe("the rendered panel", () => {
  it("shows a disabled affordance as a word, not a broken control", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><AiStatusPanel status={status()} /></LocaleProvider>);
    expect(html).toContain("Off: embedding search");
    // SPEC §14 acceptance 7: an unavailable affordance is visibly disabled, not an error and not
    // a button that will fail when pressed.
    expect(html).not.toContain("<button");
  });

  it("prints no percentage", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><AiStatusPanel status={status()} /></LocaleProvider>);
    expect(html).not.toContain("%");
  });

  it("is quiet about caching unless the answer was cached", () => {
    const fresh = renderToString(<LocaleProvider initialLocale="en"><AiStatusPanel status={status()} /></LocaleProvider>);
    const cached = renderToString(<LocaleProvider initialLocale="en"><AiStatusPanel status={status({ cached: true })} /></LocaleProvider>);
    expect(fresh).not.toContain("cached");
    expect(cached).toContain("cached");
  });
});
