/** A failed people read must show its error, not an empty omnibox. */

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchPeopleDirectory: vi.fn().mockRejectedValue(new Error("directorio caído")),
  };
});

import { TreeStudio } from "./tree-studio";

describe("TreeStudio error state", () => {
  it("shows a failed people read", async () => {
    render(<TreeStudio onOpenPersonPage={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("directorio caído");
  });
});
