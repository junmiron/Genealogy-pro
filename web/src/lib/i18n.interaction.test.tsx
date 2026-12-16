/** The Estado override switches the catalog in place. */

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { LocaleProvider } from "./i18n";
import { LocaleSwitch } from "../views/dashboard";

afterEach(cleanup);

describe("locale switch", () => {
  it("renders the chosen locale and switches on click", async () => {
    const user = userEvent.setup();
    render(
      <LocaleProvider initialLocale="es">
        <LocaleSwitch />
      </LocaleProvider>
    );

    expect(screen.getByText("Idioma")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Español" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );

    await user.click(screen.getByRole("button", { name: "English" }));

    expect(screen.getByText("Language")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
  });
});
