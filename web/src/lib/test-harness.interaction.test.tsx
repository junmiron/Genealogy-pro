/** Smoke test for the interaction harness: jsdom renders and clicks; node-only tests are unaffected. */

import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

function Counter() {
  const [count, setCount] = useState(0);
  return <button onClick={() => setCount(count + 1)}>count {count}</button>;
}

describe("interaction harness", () => {
  it("renders and clicks in jsdom", async () => {
    render(<Counter />);
    const button = screen.getByRole("button", { name: "count 0" });
    await userEvent.click(button);
    expect(screen.getByRole("button", { name: "count 1" })).toBeInTheDocument();
  });
});
