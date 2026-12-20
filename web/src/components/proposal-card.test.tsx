/** Component tests for the queue (Task 1.12; SPEC §11 "component tests on evidence paths").

Rendered with `react-dom/server` rather than a browser DOM: the promise being tested is about the
markup a decision depends on — two buttons, both inert until a reason exists — and that is readable
from the rendered string without pulling in jsdom. No new dependency (SPEC §12), same assertions.
*/

import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { LocaleProvider } from "../lib/i18n";

import { describe, expect, it } from "vitest";

import { QueueEntry } from "../lib/api";
import { ProposalCard } from "./proposal-card";

function entry(confidence: number | null = 91): QueueEntry {
  return {
    proposal: {
      id: "PRS-1",
      source_id: "SRC-1",
      subject_person_id: "PER-1",
      claim_type: "birth",
      extracted_text: "nació el 3 de enero de 1884",
      model_id: "qwen2.5-7b-instruct",
      prompt_hash: "0".repeat(64),
      status: "pending",
      value: "3 January 1884",
      event_date: "1884-01-03",
      media_id: null,
      transcript_segment_ids: [],
      page_number: 21,
      confidence,
      match_status: null,
      match_reason: null,
      decision_note: null,
      result_claim_id: null,
      created_at: "2026-10-31T09:00:00Z",
      decided_at: null,
    },
    person: { id: "PER-1", label: "Aurora Núñez", normalized_name: "nunez, aurora" },
    source: {
      id: "SRC-1",
      citation: "Acta de bautismo 3-1-1884, parroquia de Cambados",
      title: "Acta de bautismo",
      tier: "primary",
      record_date: "1884",
    },
  };
}

function renderEn(node: ReactElement): string {
  return renderToString(<LocaleProvider initialLocale="en">{node}</LocaleProvider>);
}

function render(note: string, busy = false, value = "3 January 1884", eventDate = "1884-01-03"): string {
  return renderEn(
    <ProposalCard
      entry={entry()}
      note={note}
      value={value}
      eventDate={eventDate}
      busy={busy}
      onNote={() => undefined}
      onValue={() => undefined}
      onEventDate={() => undefined}
      onAccept={() => undefined}
      onReject={() => undefined}
    />
  );
}

describe("the two buttons", () => {
  it("both exist, as separate actions", () => {
    const html = render("compared with the scan");
    expect(html).toContain("Accept as evidence");
    expect(html).toContain("Reject");
  });

  it("neither works before a reason is written", () => {
    const html = render("");
    const disabled = html.match(/disabled=""/g) ?? [];
    // Exactly the two decision buttons are inert; nothing else on the card is disabled.
    expect(disabled).toHaveLength(2);
    expect(html).toContain("a reason is required");
  });

  it("both work once a reason exists", () => {
    const html = render("the page says it and the index agrees");
    expect(html).not.toContain("disabled=");
    expect(html).not.toContain("a reason is required");
  });

  it("a whitespace-only reason is still no reason", () => {
    expect(render("   ").match(/disabled=""/g)).toHaveLength(2);
  });

  it("a decision already in flight is inert too", () => {
    const html = render("checked", true);
    expect(html.match(/disabled=""/g)).toHaveLength(2);
    expect(html).toContain("deciding…");
  });
});

describe("what the reviewer is shown", () => {
  it("the source the model was shown, not just its id", () => {
    expect(render("x")).toContain("parroquia de Cambados");
  });

  it("the model's own words, verbatim", () => {
    expect(render("x")).toContain("nació el 3 de enero de 1884");
  });

  it("the confidence as a sentence, never a bare percentage", () => {
    const html = render("x");
    expect(html).not.toContain("%");
    expect(html).toContain("fairly sure");
  });

  it("the endorsement fields start filled with what the model extracted", () => {
    const html = render("x");
    expect(html).toContain('value="3 January 1884"');
    expect(html).toContain('value="1884-01-03"');
  });

  it("an edited value is signalled, so the reviewer knows the claim is not verbatim", () => {
    const html = render("the day is the 5th", false, "5 January 1884", "1884-01-03");
    expect(html).toContain("corrected before accepting");
    // The model's own words are still on the card, unedited.
    expect(html).toContain("nació el 3 de enero de 1884");
  });

  it("an unedited endorsement says nothing about correction", () => {
    expect(render("checked")).not.toContain("corrected before accepting");
  });

  it("a missing confidence is named, not guessed at", () => {
    const html = renderEn(
      <ProposalCard
        entry={entry(null)}
        note="x"
        value=""
        eventDate=""
        busy={false}
        onNote={() => undefined}
        onValue={() => undefined}
        onEventDate={() => undefined}
        onAccept={() => undefined}
        onReject={() => undefined}
      />
    );
    expect(html).toContain("no confidence reported");
  });
});

describe("an uncertain arrival row", () => {
  function arrival(matchStatus: string | null, matchReason: string | null): QueueEntry {
    const base = entry();
    return {
      ...base,
      proposal: {
        ...base.proposal,
        claim_type: "migration",
        extracted_text:
          "Apellido\tNombre\tBarco\nFERREIRO\tMANUEL\tCONTE GRANDE",
        value: "Buenos Aires",
        event_date: "1950-05-28",
        match_status: matchStatus,
        match_reason: matchReason,
      },
    };
  }

  function renderArrival(one: QueueEntry): string {
    return renderEn(
      <ProposalCard
        entry={one}
        note="checked against the page"
        value={one.proposal.value ?? ""}
        eventDate={one.proposal.event_date ?? ""}
        busy={false}
        onNote={() => undefined}
        onValue={() => undefined}
        onEventDate={() => undefined}
        onAccept={() => undefined}
        onReject={() => undefined}
      />
    );
  }

  it("says it is uncertain, and why", () => {
    const html = renderArrival(arrival("uncertain", "name similarity 0.70 below the threshold"));
    expect(html).toContain("Uncertain match");
    expect(html).toContain("name similarity 0.70 below the threshold");
  });

  it("a confident row carries no uncertainty label", () => {
    expect(renderArrival(arrival("confident", "name match"))).not.toContain("Uncertain match");
  });

  it("keeps the extract's line breaks and tabs, so the row stays a row", () => {
    const html = renderArrival(arrival("uncertain", "why"));
    expect(html).toContain("Apellido\tNombre\tBarco\nFERREIRO");
    expect(html).toContain("white-space:pre-wrap");
  });
});
