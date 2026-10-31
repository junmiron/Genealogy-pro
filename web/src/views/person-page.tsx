/** One person, one page (Task 1.13; SPEC §9).

The page has no opinions of its own: it asks the server for the person's tree and chronology and
renders them. The two controls change only *how much is shown* (depth, whether gaps are drawn as
dashed edges), never the rule that decides what qualifies — that stays in the policy object on the
server.
*/

import { useState } from "react";

import { fetchPersonPage, PersonPage } from "../lib/api";
import { identityLine } from "../lib/tree-format";
import { TimelinePanel } from "../components/timeline-panel";
import { TreePanel } from "../components/tree-panel";

export function PersonPageView() {
  const [personId, setPersonId] = useState("");
  const [generations, setGenerations] = useState(5);
  const [showGaps, setShowGaps] = useState(false);
  const [page, setPage] = useState<PersonPage | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(id: string, depth: number, gaps: boolean) {
    setBusy(true);
    setError("");
    try {
      // Depth and gaps are passed in, not read from state: a control change and the request it
      // triggers must describe the same read, and state has not settled yet when the handler runs.
      setPage(await fetchPersonPage(id, depth, gaps));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "the page could not be read");
      setPage(null);
    } finally {
      setBusy(false);
    }
  }

  // A page already on screen is a snapshot of one read. Changing depth or the gap toggle without
  // re-reading would show a picture the server never produced, so a change to a control on a
  // loaded page re-asks for it.
  function reloadIfLoaded(id: string, depth: number, gaps: boolean) {
    setGenerations(depth);
    setShowGaps(gaps);
    if (page !== null && id !== "") load(id, depth, gaps);
  }

  return (
    <section className="person-page">
      <form
        className="person-search"
        onSubmit={(event) => {
          event.preventDefault();
          if (personId.trim() !== "") load(personId.trim(), generations, showGaps);
        }}
      >
        <label>
          <span>Person id</span>
          <input
            type="text"
            value={personId}
            onChange={(event) => setPersonId(event.target.value)}
            placeholder="PER-…"
            aria-label="person id"
          />
        </label>
        <label>
          <span>Generations</span>
          <input
            type="number"
            value={generations}
            min={1}
            max={25}
            onChange={(event) => reloadIfLoaded(personId.trim(), Number(event.target.value), showGaps)}
          />
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={showGaps}
            onChange={(event) => reloadIfLoaded(personId.trim(), generations, event.target.checked)}
          />
          <span>draw the gaps as dashed lines</span>
        </label>
        <button type="submit" disabled={busy || personId.trim() === ""}>
          {busy ? "reading…" : "Read the tree"}
        </button>
      </form>

      {error !== "" && <p className="error">{error}</p>}

      {page !== null && (
        <>
          <h2>{page.person.label}</h2>
          <p className="person-identity">{identityLine(page.person)}</p>
          <p className="person-id">{page.person.id}</p>
          <TreePanel tree={page.tree} />
          <TimelinePanel timeline={page.timeline} />
        </>
      )}
    </section>
  );
}
