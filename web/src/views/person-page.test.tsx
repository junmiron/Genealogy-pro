/** The person page must be empty until the server says something (Task 1.13; SPEC §9, §11).

Rendered with `renderToString`, so this is a real test of the shipped markup with no browser: the
guards that matter are the ones that stop the page *claiming* a family before a read has happened.
The depth control is bounded by the same ceiling the traversal enforces, so the UI cannot ask for a
walk the store would refuse and then explain a different result.
*/

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { PersonPageView } from "./person-page";

describe("person page before any read", () => {
  const html = renderToString(<PersonPageView />);

  it("asks for a person instead of asserting one", () => {
    expect(html).toContain("Id de la persona");
    // No tree, no chronology, no witness count: nothing about a family is on screen yet.
    expect(html).not.toContain("Chronology");
    expect(html).not.toContain("lines drawn at");
    expect(html).not.toContain("documents behind it");
  });

  it("will not submit an empty search", () => {
    expect(html).toContain("disabled");
    expect(html).toContain("Leer el árbol");
  });

  it("defaults to the depth the read model defaults to", () => {
    expect(html).toContain('value="5"');
    // 25 is the traversal port's own ceiling (MAX_TRAVERSAL_DEPTH); the form cannot ask past it.
    expect(html).toContain('max="25"');
    expect(html).toContain('min="1"');
  });

  it("draws gaps only when the researcher asks for them", () => {
    expect(html).not.toContain("checked");
    expect(html).toContain("dibujar los huecos como líneas punteadas");
  });

  it("prints no percentage anywhere on the page", () => {
    expect(html).not.toContain("%");
  });

  it("offers a report only after a person has been read", () => {
    // Nothing is loaded yet, so there is nothing to print: a link to a report for an empty id
    // would be a page that claims a person the server never returned.
    expect(html).not.toContain("/report");
  });
});
