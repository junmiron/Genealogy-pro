import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ErrorBanner } from "./error-banner";

describe("ErrorBanner", () => {
  it("renders nothing without a message", () => {
    const { container } = render(<ErrorBanner message="" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("announces the message as an alert", () => {
    render(<ErrorBanner message="No se pudo cargar el catálogo." />);
    expect(screen.getByRole("alert")).toHaveTextContent("No se pudo cargar el catálogo.");
  });
});
