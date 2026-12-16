/** The run queue in the deep research panel: items and their states, confirmation, and the paste
 * box. The API is mocked at the module boundary, so these tests check what the screen does with
 * what the server sends, not the server. */

import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { OpenRegisterSource, ResearchItem, ResearchRunCreated } from "../lib/api";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchAiStatus: vi.fn().mockResolvedValue({
      backend: "none",
      base_url: "",
      available: false,
      reason: "no server",
      guidance: null,
      note: null,
      models: [],
      off: [],
      cached: false,
    }),
    fetchPacksSources: vi.fn().mockResolvedValue([]),
    createResearchRun: vi.fn(),
    fetchResearchItems: vi.fn(),
    confirmResearchItem: vi.fn(),
    pasteResearchItem: vi.fn(),
    startAssistedSearch: vi.fn(),
    answerAssistedSearch: vi.fn(),
  };
});

import {
  answerAssistedSearch,
  confirmResearchItem,
  createResearchRun,
  fetchPacksSources,
  fetchResearchItems,
  pasteResearchItem,
  startAssistedSearch,
} from "../lib/api";
import { DeepResearchPanel } from "./deep-research-panel";

function item(overrides: Partial<ResearchItem>): ResearchItem {
  return {
    id: "RIT-1",
    run_id: "RUN-1",
    search_key: "ar-cemla|manuel|ferreiro|1920-1980",
    source_id: "ar-cemla",
    surnames: ["ferreiro"],
    year_from: 1920,
    year_to: 1980,
    person_ids: ["PER-1"],
    state: "pending",
    state_reason: "",
    created_at: "2026-12-16T10:00:00Z",
    updated_at: "2026-12-16T10:00:00Z",
    ...overrides,
  };
}

const pending = item({});
const waiting = item({
  id: "RIT-needs",
  search_key: "es-pares|manuel|ferreiro|*",
  source_id: "es-pares",
  state: "needs_confirmation",
  state_reason: "living status unknown: no death record",
});
const skipped = item({
  id: "RIT-skip",
  search_key: "skip|PER-2",
  source_id: "skipped",
  surnames: [],
  person_ids: ["PER-2"],
  state: "skipped",
  state_reason: "living: born 2000 (26 years), no death record",
});

function a_source(id: string, method: string): OpenRegisterSource {
  return {
    id,
    name: id,
    country: "AR",
    category: "immigration",
    base_url: `https://${id}.test/`,
    search_url_template: `https://${id}.test/?n={surname}`,
    description: "",
    tier: 1,
    record_types: ["immigration_record"],
    is_custom: false,
    search_url: null,
    access_method: method,
    access_reason:
      method === "assisted"
        ? "a captcha has to be solved by the user"
        : "the terms have not been read",
  };
}

const created: ResearchRunCreated = {
  run: { id: "RUN-1", note: "", created_at: "2026-12-16T10:00:00Z" },
  items: [pending, waiting, skipped],
};

afterEach(cleanup);

beforeEach(() => {
  vi.mocked(createResearchRun).mockResolvedValue(created);
  vi.mocked(fetchResearchItems).mockResolvedValue(created.items);
});

async function prepareQueue() {
  const user = userEvent.setup();
  render(<DeepResearchPanel personId="PER-1" />);
  await user.click(screen.getByRole("button", { name: /Preparar búsquedas/ }));
  return user;
}

describe("DeepResearchPanel queue", () => {
  it("prepares a run for the selected person and lists states with their reasons", async () => {
    await prepareQueue();

    expect(createResearchRun).toHaveBeenCalledWith(["PER-1"]);
    const list = await screen.findByRole("list", { name: "cola de búsquedas" });
    expect(fetchResearchItems).toHaveBeenCalledWith("RUN-1", { limit: 50 });
    expect(within(list).getByText("ar-cemla")).toBeInTheDocument();
    expect(within(list).getByText("pending")).toBeInTheDocument();
    expect(within(list).getByText("needs_confirmation")).toBeInTheDocument();
    expect(within(list).getByText(/living status unknown/)).toBeInTheDocument();
    expect(within(list).getByText(/living: born 2000/)).toBeInTheDocument();
  });

  it("confirms a waiting item and then offers its paste box", async () => {
    vi.mocked(confirmResearchItem).mockResolvedValue({
      ...waiting,
      state: "pending",
      state_reason: "living status confirmed by the user",
    });
    const user = await prepareQueue();

    await user.click(screen.getByRole("button", { name: "Confirmar que puede buscarse" }));

    expect(confirmResearchItem).toHaveBeenCalledWith("RIT-needs");
    expect(await screen.findByText("living status confirmed by the user")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Pegar resultados" })).toHaveLength(2);
  });

  it("pastes a page, records the outcome and shows the warning", async () => {
    vi.mocked(pasteResearchItem).mockResolvedValue({
      item_id: pending.id,
      outcome: "found",
      state: "done",
      rows: ["row 1", "row 2"],
      reasons: [],
      warning: "the source returned a full page; the list may be cut short",
      proposal_ids: ["PRO-1"],
    });
    const user = await prepareQueue();

    await user.click(screen.getByRole("button", { name: "Pegar resultados" }));
    await user.type(screen.getByLabelText("resultados pegados"), "tabla pegada");
    await user.click(screen.getByRole("button", { name: "Procesar resultados" }));

    expect(pasteResearchItem).toHaveBeenCalledWith(pending.id, "tabla pegada", {
      ai_backend: undefined,
      model_id: undefined,
    });
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("found");
    expect(result).toHaveTextContent("2 fila(s)");
    expect(result).toHaveTextContent("1 propuesta(s) pendiente(s)");
    expect(result).toHaveTextContent("cut short");
    expect(screen.queryByRole("button", { name: "Procesar resultados" })).not.toBeInTheDocument();
  });

  it("shows the server's message when a paste is refused", async () => {
    vi.mocked(pasteResearchItem).mockRejectedValue(
      new Error("item RIT-1 already ended as done")
    );
    const user = await prepareQueue();

    await user.click(screen.getByRole("button", { name: "Pegar resultados" }));
    await user.type(screen.getByLabelText("resultados pegados"), "tabla pegada");
    await user.click(screen.getByRole("button", { name: "Procesar resultados" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("already ended as done");
  });

  it("offers the in-app search only on a permitted source", async () => {
    vi.mocked(fetchPacksSources).mockResolvedValue([
      a_source("ar-cemla", "assisted"),
      a_source("es-pares", "manual"),
    ]);
    vi.mocked(fetchResearchItems).mockResolvedValue([
      pending,
      { ...pending, id: "RIT-manual", source_id: "es-pares", search_key: "es-pares|x|*" },
    ]);
    await prepareQueue();

    const list = await screen.findByRole("list", { name: "cola de búsquedas" });
    const [assistedItem, manualItem] = within(list).getAllByRole("listitem");
    expect(
      await within(assistedItem).findByRole("button", { name: "Buscar en la app" })
    ).toBeInTheDocument();
    // A manual source offers the link and the paste box only.
    expect(
      within(manualItem).queryByRole("button", { name: "Buscar en la app" })
    ).not.toBeInTheDocument();
    expect(within(manualItem).getByRole("link", { name: /Abrir búsqueda/ })).toBeInTheDocument();
    expect(within(manualItem).getByRole("button", { name: "Pegar resultados" })).toBeInTheDocument();
  });

  it("relays the captcha and sends the answer into the session", async () => {
    vi.mocked(fetchPacksSources).mockResolvedValue([a_source("ar-cemla", "assisted")]);
    vi.mocked(fetchResearchItems).mockResolvedValue([pending]);
    vi.mocked(startAssistedSearch).mockResolvedValue({
      item_id: pending.id,
      kind: "challenge",
      message: "the source asks for a captcha",
      session_id: "SESSION-1",
      challenge: { kind: "image", image: "cG5n", note: "the image captcha guards the search" },
      pasted: null,
      state: "waiting_user",
    });
    vi.mocked(answerAssistedSearch).mockResolvedValue({
      item_id: pending.id,
      kind: "results",
      message: "the results were read",
      session_id: null,
      challenge: null,
      pasted: {
        item_id: pending.id,
        outcome: "found",
        state: "done",
        rows: ["row"],
        reasons: [],
        warning: null,
        proposal_ids: ["PRO-1"],
      },
      state: "done",
    });
    const user = await prepareQueue();

    await user.click(await screen.findByRole("button", { name: "Buscar en la app" }));

    expect(startAssistedSearch).toHaveBeenCalledWith(pending.id);
    const field = await screen.findByRole("textbox", { name: "Respuesta del captcha" });
    await user.type(field, "1234");
    await user.click(screen.getByRole("button", { name: "Enviar respuesta" }));

    expect(answerAssistedSearch).toHaveBeenCalledWith(pending.id, "SESSION-1", "1234");
    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("found");
    expect(result).toHaveTextContent("1 propuesta(s) pendiente(s)");
  });

  it("shows the server's reason when an assisted search is refused", async () => {
    vi.mocked(fetchPacksSources).mockResolvedValue([a_source("ar-cemla", "assisted")]);
    vi.mocked(fetchResearchItems).mockResolvedValue([pending]);
    vi.mocked(startAssistedSearch).mockRejectedValue(
      new Error("ar-cemla: the terms have not been read")
    );
    const user = await prepareQueue();

    await user.click(await screen.findByRole("button", { name: "Buscar en la app" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("terms have not been read");
  });

  it("does not offer to prepare a queue without a selected person", () => {
    render(<DeepResearchPanel personId="" />);

    expect(screen.getByRole("button", { name: /Preparar búsquedas/ })).toBeDisabled();
  });
});
