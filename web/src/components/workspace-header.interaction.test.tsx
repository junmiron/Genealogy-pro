/** A failed tree list read must show its error, not an empty selector. */

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchWorkspaceTrees: vi.fn().mockRejectedValue(new Error("árboles caídos")),
  };
});

import { WorkspaceHeader } from "./workspace-header";

afterEach(cleanup);

describe("WorkspaceHeader error state", () => {
  it("shows a failed tree read", async () => {
    render(<WorkspaceHeader activeTab="tree" onSelectTab={() => {}} />);
    expect(await screen.findByText("árboles caídos")).toBeInTheDocument();
  });
});

describe("WorkspaceHeader dialogs", () => {
  it("opens the create-tree dialog modally, closes on Escape and restores focus", async () => {
    const user = userEvent.setup();
    render(<WorkspaceHeader activeTab="tree" onSelectTab={() => {}} />);

    const trigger = screen.getByRole("button", { name: /Nuevo Árbol/ });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "🌱 Crear Nuevo Árbol Genealógico" });
    expect(dialog).toHaveAttribute("open");

    fireEvent(dialog, new Event("cancel"));
    await waitFor(() => expect(dialog).not.toHaveAttribute("open"));
    await waitFor(() => expect(trigger).toHaveFocus());
  });
});
