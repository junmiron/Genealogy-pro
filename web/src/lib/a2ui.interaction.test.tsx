/** The A2UI adapter draws a described card and returns its action. */

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { A2uiCard, cardMessages, type CaptchaCard } from "./a2ui";

afterEach(cleanup);

const captcha: CaptchaCard = {
  kind: "captcha",
  surfaceId: "captcha-1",
  prompt: "Solve the captcha",
  imageUrl: "data:image/png;base64,AAAA",
  fieldLabel: "Respuesta",
  submitLabel: "Enviar",
  actionName: "captcha_answer",
};

describe("A2UI adapter", () => {
  it("describes the captcha card as A2UI messages", () => {
    const messages = cardMessages(captcha);
    expect(messages[0]).toMatchObject({
      version: "v0.9",
      createSurface: { surfaceId: "captcha-1" },
    });
  });

  it("draws the captcha and returns the typed answer as the action", async () => {
    const user = userEvent.setup();
    const onAction = vi.fn();
    const { container } = render(<A2uiCard card={captcha} onAction={onAction} />);

    const field = await screen.findByRole("textbox", { name: "Respuesta" });
    await user.type(field, "1234");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(onAction).toHaveBeenCalledWith({
      name: "captcha_answer",
      context: { answer: "1234" },
    });
    expect(container.innerHTML).not.toBe("");
  });

  it("draws a candidate card", async () => {
    render(
      <A2uiCard
        card={{
          kind: "candidates",
          surfaceId: "c-1",
          title: "Candidatos",
          rows: ["MIRON, ARNOLDO 19", "MIRON, AURORA 8"],
        }}
        onAction={() => {}}
      />
    );
    expect(await screen.findByText("Candidatos")).toBeInTheDocument();
    expect(screen.getByText("MIRON, ARNOLDO 19")).toBeInTheDocument();
  });
});
