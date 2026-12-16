/** The catalog is complete in both locales, and locale resolution has one rule. */

import { describe, expect, it } from "vitest";

import { catalog, GLOSSARY, resolveLocale, translate } from "./i18n";

describe("catalog", () => {
  it("has a non-empty es and en string for every key", () => {
    for (const [key, entry] of Object.entries(catalog)) {
      expect(entry.es.trim(), `${key}.es`).not.toBe("");
      expect(entry.en.trim(), `${key}.en`).not.toBe("");
    }
  });

  it("has both languages for every glossary term", () => {
    for (const [term, entry] of Object.entries(GLOSSARY)) {
      expect(entry.es.trim(), `${term}.es`).not.toBe("");
      expect(entry.en.trim(), `${term}.en`).not.toBe("");
    }
  });
});

describe("resolveLocale", () => {
  it("prefers the stored choice over the browser", () => {
    expect(resolveLocale("en", "es-AR")).toBe("en");
    expect(resolveLocale("es", "en-US")).toBe("es");
  });

  it("falls back to the browser language, Spanish only when it says so", () => {
    expect(resolveLocale(null, "es-AR")).toBe("es");
    expect(resolveLocale(null, "es")).toBe("es");
    expect(resolveLocale(null, "en-US")).toBe("en");
    expect(resolveLocale(null, "fr-FR")).toBe("en");
    expect(resolveLocale("fr", "es-MX")).toBe("es");
  });
});

describe("translate", () => {
  it("renders the active locale", () => {
    expect(translate("es", "nav.destination.arbol")).toBe("Árbol");
    expect(translate("en", "nav.destination.arbol")).toBe("Tree");
  });

  it("fills {placeholders} and leaves unknown ones alone", () => {
    expect(translate("en", "header.personCount", { count: 3 })).toBe("3 people");
    expect(translate("es", "header.personCount", { count: 3 })).toBe("3 personas");
    expect(translate("en", "header.packs", { packs: "AR · ES" })).toBe("Packs: AR · ES");
    expect(translate("en", "header.packs")).toBe("Packs: {packs}");
  });
});
