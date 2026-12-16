/** A failed profile read must show its error inside the drawer. */

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    fetchPersonPage: vi.fn().mockRejectedValue(new Error("ficha caída")),
    fetchPersonRelationships: vi.fn().mockResolvedValue([]),
  };
});

import type { TreeNode } from "../lib/api";
import { ProfileDrawer } from "./profile-drawer";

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

describe("ProfileDrawer error state", () => {
  it("shows a failed profile read", async () => {
    render(
      <ProfileDrawer
        node={node}
        onClose={() => {}}
        onOpenPersonPage={() => {}}
        onAddRelative={() => {}}
      />
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("ficha caída");
  });
});
