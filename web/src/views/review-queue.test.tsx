/** The queue view cannot decide, and cannot show a decision before a read (Task 1.12; SPEC §11).

Two things this view must never do: hand the researcher an accept/reject control for a proposal the
server has not delivered, and imply that a machine suggestion is already a fact. `renderToString`
never runs the `useEffect` that fetches, so this is exactly the first paint: a headline, the rule
written on the screen, and nothing else.
*/

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ReviewQueue } from "./review-queue";

describe("review queue before the server has answered", () => {
  const html = renderToString(<ReviewQueue />);

  it("shows no proposal and no decision control", () => {
    expect(html).not.toContain("Accept");
    expect(html).not.toContain("Reject");
    expect(html).not.toContain("<button");
  });

  it("states plainly that a machine read is not a fact", () => {
    expect(html).toContain("Nada de esto es un hecho hasta que usted lo diga");
  });

  it("keeps the proof gate in the wording", () => {
    // Accepting makes a hypothesis; SPEC §5 still has to be satisfied before anything is proven.
    expect(html).toContain("la puerta de prueba todavía tiene que coincidir");
  });

  it("prints no percentage", () => {
    expect(html).not.toContain("%");
  });

  it("reports a filter rather than a verdict when the queue is empty", () => {
    const rendered = renderToString(<ReviewQueue person="PER-1" />);
    expect(rendered).toContain("Cargando la cola");
    expect(rendered).not.toContain("Nada en espera.");
  });
});
