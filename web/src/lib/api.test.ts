/** The API client's contract with the queue (Task 1.12).

These tests stub `fetch` rather than starting a server: what is being checked is the client's
behaviour when the server answers — including when it refuses. The refusal path matters most,
because a client that swallows a 422 and shows an empty queue looks identical to a queue that is
genuinely empty, and a researcher would conclude there was nothing to review when in fact the
decision was rejected.
*/

import { afterEach, describe, expect, it, vi } from "vitest";

import { acceptProposal, fetchQueue, rejectProposal, searchArchive } from "./api";

function stub(response: { ok: boolean; status: number; body: unknown }): void {
  vi.stubGlobal(
    "fetch",
    async (_url: string, _init?: RequestInit) => ({
      ok: response.ok,
      status: response.status,
      json: async () => response.body,
    })
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("listing the queue", () => {
  it("returns the entries the server sent", async () => {
    stub({ ok: true, status: 200, body: [{ proposal: { id: "PRS-1" } }] });
    const entries = await fetchQueue();
    expect(entries).toEqual([{ proposal: { id: "PRS-1" } }]);
  });

  it("escapes the person filter instead of pasting it into the URL", async () => {
    let url = "";
    vi.stubGlobal("fetch", async (target: string) => {
      url = target;
      return { ok: true, status: 200, json: async () => [] };
    });

    await fetchQueue("PER-1&person=PER-2");
    expect(url).toBe("/api/review/queue?person=PER-1%26person%3DPER-2");
  });

  it("asks for nothing when no filter is given", async () => {
    let url = "";
    vi.stubGlobal("fetch", async (target: string) => {
      url = target;
      return { ok: true, status: 200, json: async () => [] };
    });

    await fetchQueue();
    expect(url).toBe("/api/review/queue");
  });
});

describe("a refusal is reported, not swallowed", () => {
  it("surfaces the server's reason for a blank note", async () => {
    stub({
      ok: false,
      status: 422,
      body: {
        error: "MissingReasonError",
        message: "accepting a suggestion needs a note",
      },
    });

    await expect(acceptProposal("PRS-1", "")).rejects.toThrow("accepting a suggestion needs a note");
  });

  it("surfaces the server's reason for an already-decided entry", async () => {
    stub({
      ok: false,
      status: 409,
      body: { error: "AlreadyDecidedError", message: "already accepted" },
    });

    await expect(rejectProposal("PRS-1", "changed my mind")).rejects.toThrow("already accepted");
  });

  it("surfaces FastAPI detail text when the endpoint rejects a request", async () => {
    stub({ ok: false, status: 422, body: { detail: "birth-year filtering is unsupported" } });

    await expect(fetchQueue()).rejects.toThrow("birth-year filtering is unsupported");
  });

  it("falls back to the status when the body carries no message", async () => {
    stub({ ok: false, status: 500, body: null });

    await expect(fetchQueue()).rejects.toThrow(/request to \/api\/review\/queue failed \(500\)/);
  });

  it("does not call an empty queue an error", async () => {
    stub({ ok: true, status: 200, body: [] });
    expect(await fetchQueue()).toEqual([]);
  });
});

describe("archive discovery requests", () => {
  it("sends only the normalized search fields to the selected provider", async () => {
    let url = "";
    let body = "";
    vi.stubGlobal("fetch", async (target: string, init?: RequestInit) => {
      url = target;
      body = String(init?.body);
      return {
        ok: true,
        status: 200,
        json: async () => ({ provider_id: "openarchieven", total_found: 0, hits: [], fetched_at: "now" }),
      };
    });

    await searchArchive("openarchieven", { name: "Aurora Núñez", event_place: "Cambados" });
    expect(url).toBe("/api/archive/openarchieven/search");
    expect(JSON.parse(body)).toEqual({ name: "Aurora Núñez", event_place: "Cambados" });
  });
});

describe("the correction is sent as the server expects it", () => {
  it("omits a correction entirely when there is none", async () => {
    let sentBody = "";
    vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
      sentBody = String(init?.body);
      return { ok: true, status: 200, json: async () => ({ proposal_id: "PRS-1" }) };
    });

    await acceptProposal("PRS-1", "checked the scan");
    expect(JSON.parse(sentBody)).toEqual({ note: "checked the scan" });
  });

  it("sends the corrected value and date alongside the note", async () => {
    let sentBody = "";
    vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
      sentBody = String(init?.body);
      return { ok: true, status: 200, json: async () => ({ proposal_id: "PRS-1" }) };
    });

    await acceptProposal("PRS-1", "the day is 5, not 3", {
      value: "5 January 1884",
      event_date: "1884-01-05",
    });
    expect(JSON.parse(sentBody)).toEqual({
      note: "the day is 5, not 3",
      value: "5 January 1884",
      event_date: "1884-01-05",
    });
  });
});
