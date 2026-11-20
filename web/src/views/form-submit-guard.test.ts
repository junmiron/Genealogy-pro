// @ts-nocheck
/** Source-scan guard: a multi-button form must not read its action via new FormData().

`new FormData(form)` deliberately excludes the pressed button, so `get("action")` is always
null and every button silently runs the first branch. The pressed button is the event's
submitter (`(event.nativeEvent as SubmitEvent).submitter`). This test fails when the bad
idiom is reintroduced in a view that has more than one submit button.
*/
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const VIEWS_DIR = join(__dirname, ".");

describe("form submit guard", () => {
  it("no multi-button form reads its action via new FormData()", () => {
    const files = readdirSync(VIEWS_DIR).filter((f) => f.endsWith(".tsx"));
    const offenders: string[] = [];
    for (const file of files) {
      const src = readFileSync(join(VIEWS_DIR, file), "utf8");
      if (!src.includes("new FormData(")) continue;
      const submitCount = (src.match(/type="submit"/g) ?? []).length;
      if (submitCount > 1) {
        offenders.push(`${file} (${submitCount} submit buttons, uses new FormData)`);
      }
    }
    expect(offenders).toEqual([]);
  });
});
