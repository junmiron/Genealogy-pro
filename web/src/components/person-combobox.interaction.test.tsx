/** The person control filters, orders recent persons first, and selects by click or Enter. */

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup } from "@testing-library/react";

import { PersonCombobox } from "./person-combobox";

afterEach(cleanup);

const people = [
  { id: "PER-1", label: "Aurora Núñez" },
  { id: "PER-2", label: "Braulio Mirón" },
];
const recentPersons = [{ id: "PER-2", label: "Braulio Mirón" }];

describe("PersonCombobox", () => {
  it("lists recent persons first and filters as the user types", () => {
    render(
      <PersonCombobox people={people} recentPersons={recentPersons} value={null} onSelect={() => {}} />
    );
    fireEvent.focus(screen.getByRole("combobox"));
    const options = screen.getAllByRole("option");
    expect(options[0]).toHaveTextContent("Braulio Mirón");

    fireEvent.change(screen.getByRole("combobox"), { target: { value: "aurora" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option")).toHaveTextContent("Aurora Núñez");
  });

  it("selects by click and by Enter", () => {
    const onSelect = vi.fn();
    render(
      <PersonCombobox people={people} recentPersons={[]} value={null} onSelect={onSelect} />
    );
    fireEvent.focus(screen.getByRole("combobox"));
    fireEvent.mouseDown(screen.getAllByRole("option")[0]);
    expect(onSelect).toHaveBeenCalledWith(people[0]);

    fireEvent.focus(screen.getByRole("combobox"));
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
    expect(onSelect).toHaveBeenCalledTimes(2);
  });

  it("opens the selected person on request", () => {
    const onOpen = vi.fn();
    render(
      <PersonCombobox
        people={people}
        recentPersons={[]}
        value={people[1]}
        onSelect={() => {}}
        onOpen={onOpen}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Abrir Braulio Mirón" }));
    expect(onOpen).toHaveBeenCalledWith(people[1]);
  });
});
