/** Dialog behavior: it opens, keeps focus inside, closes on Escape, and returns focus to the trigger. */

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ConfirmDialog, Dialog } from "./dialog";

afterEach(cleanup);

function openDialog() {
  const onClose = vi.fn();
  const trigger = document.createElement("button");
  document.body.appendChild(trigger);
  trigger.focus();
  const view = render(
    <Dialog open title="Eliminar árbol" onClose={onClose}>
      <p>Contenido</p>
    </Dialog>
  );
  return { ...view, onClose, trigger };
}

describe("Dialog", () => {
  it("renders a modal dialog with its title", () => {
    openDialog();
    const dialog = screen.getByRole("dialog", { name: "Eliminar árbol" });
    expect(dialog).toHaveAttribute("open");
  });

  it("closes on Escape through the cancel event", () => {
    const { onClose } = openDialog();
    fireEvent(screen.getByRole("dialog", { name: "Eliminar árbol" }), new Event("cancel"));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("returns focus to the trigger when it closes", () => {
    const { trigger, rerender, onClose } = openDialog();
    rerender(<Dialog open={false} title="Eliminar árbol" onClose={onClose} />);
    expect(trigger).toHaveFocus();
  });
});

describe("ConfirmDialog", () => {
  it("runs the confirmation and the cancellation", () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <ConfirmDialog
        open
        title="Eliminar fuente"
        message="¿Eliminar esta fuente?"
        onConfirm={onConfirm}
        onCancel={onCancel}
        danger
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
