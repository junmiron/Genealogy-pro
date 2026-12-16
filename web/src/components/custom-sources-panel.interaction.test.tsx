/** Deleting a custom source goes through the in-app confirmation, never a native confirm. */

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(cleanup);

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchCustomSources: vi.fn().mockResolvedValue([
      {
        id: "SRC-1",
        name: "PARES",
        base_url: "https://pares.cultura.gob.es/",
        search_url_template: "https://pares.cultura.gob.es/search?q={surname}",
        country: "ES",
        record_types: ["parish"],
        tier: 1,
        description: "",
        created_at: "2026-01-01T00:00:00",
      },
    ]),
    deleteCustomSource: vi.fn().mockResolvedValue({ status: "ok", id: "SRC-1" }),
  };
});

import * as api from "../lib/api";
import { CustomSourcesPanel } from "./custom-sources-panel";

describe("CustomSourcesPanel delete", () => {
  it("deletes a source only after the confirmation", async () => {
    const user = userEvent.setup();
    render(<CustomSourcesPanel />);

    await user.click(await screen.findByRole("button", { name: "Eliminar" }));
    expect(api.deleteCustomSource).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog", { name: "Eliminar fuente" });
    await user.click(within(dialog).getByRole("button", { name: "Sí, eliminar" }));
    await waitFor(() => expect(api.deleteCustomSource).toHaveBeenCalledWith("SRC-1"));
  });
});
