/** The dashboard invents nothing before the server answers (Task 1.17; SPEC §11, §14 acceptance 1a).

`renderToString` does not run `useEffect`, so this is the state a first paint really shows: no
coverage report yet. What matters is that the empty state is honest — it never shows a person count
as a headline, never shows a percentage, and never shows a gap list the server has not produced.
The moment a report does arrive, the panel's own tests cover how it is worded; this test covers what
the view does *not* say when it has nothing to say.
*/

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Dashboard } from "./dashboard";

describe("dashboard before the coverage report exists", () => {
  const html = renderToString(<Dashboard />);

  it("says it is reading rather than reporting", () => {
    expect(html).toContain("Leyendo la base de datos");
  });

  it("shows no coverage numbers it has not read", () => {
    expect(html).not.toContain("source coverage:");
    expect(html).not.toContain("Cheapest next steps");
    expect(html).not.toContain("no source behind a conclusion");
  });

  it("never leads with a person count", () => {
    // SPEC §14 acceptance 1a: the headline is coverage, not how many people are in the tree.
    expect(html).not.match(/<h1>\s*\d+\s*people/i);
  });

  it("prints no percentage anywhere", () => {
    expect(html).not.toContain("%");
  });

  it("makes no decision on the researcher's behalf", () => {
    // The locale override is a preference, not a research decision: strip it before checking.
    const withoutLocaleSwitch = html.replace(/<fieldset[\s\S]*?<\/fieldset>/, "");
    expect(withoutLocaleSwitch).not.toContain("<button");
  });

  it("names the model server as unprobed rather than assuming it is there", () => {
    // SPEC §14 acceptance 7: an AI affordance that has not been demonstrated is stated as absent.
    // A panel that rendered nothing at all would be indistinguishable from one that broke.
    expect(html).toContain("Servidor de modelo");
    expect(html).toContain("Aún no consultado");
  });
});
