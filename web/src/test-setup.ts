/** Vitest setup: jest-dom matchers for interaction tests. Static tests run under node unchanged. */

import "@testing-library/jest-dom/vitest";

// jsdom has no constructable stylesheets; the A2UI web components inject one on connect.
if (
  typeof CSSStyleSheet !== "undefined" &&
  typeof CSSStyleSheet.prototype.replaceSync !== "function"
) {
  CSSStyleSheet.prototype.replaceSync = function replaceSync(text: string) {
    Object.defineProperty(this, "cssText", { value: text, configurable: true });
  };
}
