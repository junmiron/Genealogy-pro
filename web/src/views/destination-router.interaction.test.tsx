/** Navigating unmounts the previous section: one route, one mounted view. */

import { render, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DestinationRouter } from "./destination-router";
import type { Route } from "../lib/workspace-store";

const props = {
  person: null,
  aiStatus: null,
  onOpenPersonPage: vi.fn(),
  onOpenChain: vi.fn(),
  onRefreshWorkspace: vi.fn(),
  onSelectSection: vi.fn(),
  onAiStatusUpdated: vi.fn(),
};

function route(section: string): Route {
  return { kind: "section", destination: "estado", section };
}

describe("DestinationRouter", () => {
  it("unmounts the previous section when the route changes", async () => {
    const { container, rerender } = render(<DestinationRouter {...props} route={route("dashboard")} />);
    await waitFor(() => expect(container.querySelector(".dashboard")).not.toBeNull());

    rerender(<DestinationRouter {...props} route={route("ai-status")} />);
    await waitFor(() => expect(container.querySelector(".dashboard")).toBeNull());
  });

  it("renders the person route with the id from the URL", async () => {
    const { container } = render(
      <DestinationRouter {...props} route={{ kind: "person", personId: "PER-9" }} />
    );
    await waitFor(() =>
      expect(container.querySelector('input[aria-label="id de la persona"]')).not.toBeNull()
    );
  });
});
