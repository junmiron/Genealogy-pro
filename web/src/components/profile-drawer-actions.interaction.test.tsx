/** Destructive profile actions go through the in-app confirmation, never a native confirm. */

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchPersonPage: vi.fn().mockResolvedValue(null),
    fetchPersonRelationships: vi.fn().mockResolvedValue([
      {
        claim_id: "C-1",
        claim_type: "parentage",
        role: "father",
        label: "Padre",
        person_id: "PER-2",
        name: "Juan Núñez",
        sex: "M",
        birth_year: null,
        death_year: null,
        lifespan: null,
        event_date: null,
      },
    ]),
    removeRelationship: vi.fn().mockResolvedValue({ status: "ok" }),
    deletePersonCanvas: vi.fn().mockResolvedValue({ status: "ok" }),
  };
});

import * as api from "../lib/api";
import type { TreeNode } from "../lib/api";
import { ProfileDrawer } from "./profile-drawer";

afterEach(cleanup);

const node: TreeNode = {
  person_id: "PER-1",
  label: "Aurora Núñez",
  generation: 0,
  relation: "self",
  birth_year: 1884,
  death_year: null,
  contested: false,
  caveat: "",
};

function renderDrawer(onClose = vi.fn()) {
  render(
    <ProfileDrawer
      node={node}
      onClose={onClose}
      onOpenPersonPage={() => {}}
      onAddRelative={() => {}}
    />
  );
  return onClose;
}

describe("ProfileDrawer destructive actions", () => {
  it("unlinks a relationship only after the confirmation", async () => {
    const user = userEvent.setup();
    renderDrawer();

    await user.click(screen.getByRole("tab", { name: "Familia" }));
    await user.click(await screen.findByRole("button", { name: "✕ Desvincular" }));
    expect(api.removeRelationship).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog", { name: "Desvincular relación" });
    await user.click(within(dialog).getByRole("button", { name: "Desvincular" }));
    await waitFor(() => expect(api.removeRelationship).toHaveBeenCalledWith("C-1", "PER-1", "PER-2"));
  });

  it("deletes the person only after the confirmation", async () => {
    const user = userEvent.setup();
    const onClose = renderDrawer();

    await user.click(screen.getByRole("button", { name: /Eliminar Persona del Árbol/ }));
    expect(api.deletePersonCanvas).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog", { name: "Eliminar persona" });
    await user.click(within(dialog).getByRole("button", { name: "Eliminar" }));
    await waitFor(() => expect(api.deletePersonCanvas).toHaveBeenCalledWith("PER-1"));
    expect(onClose).toHaveBeenCalled();
  });
});
