/** The chronology's three lists stay three lists (Task 1.13; SPEC §4, §5), and each line opens its
chain (Task 1.14).

Rendered with `react-dom/server`, like the queue card: no browser, no new dependency (SPEC §12). The
promise is narrow — a rejected conclusion must not sit on the line, an undated one must not vanish,
no percentage may appear anywhere, and a line is a button that asks the server for the chain rather
than a claim the page makes on its own.
*/

import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";

import { describe, expect, it } from "vitest";

import { TimelinePanel } from "./timeline-panel";

const TIMELINE = {
  person_id: "PER-1",
  entries: [
    {
      claim_id: "CLM-1",
      event: "birth",
      as_written: "3 de enero de 1884",
      anchor_year: 1884,
      value: null,
      status: "PROVEN",
      band: "PROVEN",
      score: 96,
      evidence_count: 2,
    },
    {
      claim_id: "CLM-2",
      event: "residence",
      as_written: "circa 1902",
      anchor_year: 1902,
      value: "living in Buenos Aires",
      status: "HYPOTHESIS",
      band: "HIGHLY_LIKELY",
      score: 88,
      evidence_count: 1,
    },
  ],
  undated: [
    {
      claim_id: "CLM-3",
      event: "occupation",
      as_written: "",
      anchor_year: null,
      value: "carpenter",
      status: "HYPOTHESIS",
      band: null,
      score: null,
      evidence_count: 1,
    },
  ],
  rejected: [
    {
      claim_id: "CLM-4",
      event: "birth",
      as_written: "1886",
      anchor_year: 1886,
      value: null,
      status: "REJECTED",
      band: "PROBABLE",
      score: 70,
      evidence_count: 1,
    },
  ],
  witness_count: 4,
};

/** The lines on the chronology itself: the ordered list, and nothing else. Undated and rejected
 * conclusions are also list items now (each opens its chain), so "on the line" has to mean the
 * `<ol>` specifically — otherwise a rejected conclusion could sneak onto the line by markup. */
function lines(html: string): string[] {
  const ordered = html.match(/<ol>(.*?)<\/ol>/);
  if (ordered === null) return [];
  return [...ordered[1].matchAll(/<li><button[^>]*>(.*?)<\/button><\/li>/g)].map((match) => match[1]);
}

describe("the chronology", () => {
  it("puts the dated, supported conclusions on the line in the server's order", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

    expect(lines(html)).toEqual([
      "3 de enero de 1884 — proven, 2 documents behind it",
      "circa 1902 — highly likely, 1 document behind it",
    ]);
  });

  it("names an undated conclusion beside the line instead of dropping it", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

    expect(html).toContain("no date on these");
    expect(html).toContain("carpenter — no band yet, 1 document behind it");
    expect(lines(html)).not.toContain("carpenter — no band yet, 1 document behind it");
    // Undated is beside the line, not on it, but it is still a conclusion a reader can open.
  });

  it("shows a rejected conclusion beside the line, never on it", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

    expect(html).toContain("decided against, not on the line");
    expect(html).toContain("1886");
    expect(lines(html).some((line) => line.includes("1886"))).toBe(false);
    expect(html.match(/<button type="button"/g)).toHaveLength(4); // 2 on the line, 1 undated, 1 rejected
  });

  it("counts distinct extracts and never prints a percentage", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

    expect(html).toContain("4 distinct extracts behind the chronology");
    expect(html).not.toContain("%");
  });

  it("makes every conclusion a door to its chain", () => {
    const html = renderToString(<LocaleProvider initialLocale="en"><TimelinePanel timeline={TIMELINE} onOpenChain={() => {}} /></LocaleProvider>);

    // The button carries no verdict of its own: it only names the claim the server will read.
    expect(html).toContain('<button type="button"')
    expect(html.match(/<button type="button"/g)).toHaveLength(4)
  });

  it("says so plainly when there is nothing dated", () => {
    const html = renderToString(
      <LocaleProvider initialLocale="en">
        <TimelinePanel
          timeline={{ person_id: "PER-9", entries: [], undated: [], rejected: [], witness_count: 0 }}
          onOpenChain={() => {}}
        />
      </LocaleProvider>
    );

    expect(html).toContain("no dated conclusion for this person yet");
    expect(html).toContain("0 distinct extracts behind the chronology");
  });
});
