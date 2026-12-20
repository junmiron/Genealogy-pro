/** The shell's one person control: a combobox over recent persons and the tree's people.
 *
 * It selects a person for the shared context; it never decides anything about them.
 */

import { useMemo, useState } from "react";

import type { PersonRef } from "../lib/workspace-store";
import { useLocale } from "../lib/i18n";

interface PersonComboboxProps {
  people: PersonRef[];
  recentPersons: PersonRef[];
  value: PersonRef | null;
  onSelect: (person: PersonRef) => void;
  onOpen?: (person: PersonRef) => void;
  limit?: number;
}

export function PersonCombobox({
  people,
  recentPersons,
  value,
  onSelect,
  onOpen,
  limit = 20,
}: PersonComboboxProps) {
  const { t } = useLocale();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  const options = useMemo(() => {
    const seen = new Set<string>();
    const pool: PersonRef[] = [];
    for (const person of [...recentPersons, ...people]) {
      if (seen.has(person.id)) continue;
      seen.add(person.id);
      pool.push(person);
    }
    const needle = query.trim().toLowerCase();
    const matched = needle
      ? pool.filter(
          (person) =>
            person.label.toLowerCase().includes(needle) ||
            person.id.toLowerCase().includes(needle)
        )
      : pool;
    return matched.slice(0, limit);
  }, [people, recentPersons, query, limit]);

  function choose(person: PersonRef) {
    onSelect(person);
    setQuery("");
    setOpen(false);
  }

  return (
    <div className="person-combobox">
      <input
        type="text"
        role="combobox"
        aria-label={t("person.search")}
        aria-expanded={open}
        aria-controls="person-combobox-options"
        aria-autocomplete="list"
        placeholder={t("person.searchPlaceholder")}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && options[0]) {
            event.preventDefault();
            choose(options[0]);
          } else if (event.key === "Escape") {
            setOpen(false);
          }
        }}
      />
      {value && (
        <button
          type="button"
          className="btn-open-person"
          onClick={() => onOpen?.(value)}
          title={t("person.open", { label: value.label })}
        >
          {t("person.open", { label: value.label })}
        </button>
      )}
      {open && options.length > 0 && (
        <ul id="person-combobox-options" role="listbox" className="person-combobox-options">
          {options.map((person) => (
            <li
              key={person.id}
              role="option"
              aria-selected={person.id === value?.id}
              onMouseDown={(event) => {
                event.preventDefault();
                choose(person);
              }}
            >
              <span>{person.label}</span> <span className="person-id">{person.id}</span>
            </li>
          ))}
        </ul>
      )}
      {open && options.length === 0 && query.trim() !== "" && (
        <div className="person-combobox-empty" role="status">
          {t("person.noMatches")}
        </div>
      )}
    </div>
  );
}
