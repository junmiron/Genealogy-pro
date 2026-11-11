/** One person, one page (Task 1.13; SPEC §9), with each conclusion opening its chain (Task 1.14).

The page has no opinions of its own: it asks the server for the person's tree, chronology and — on
a click — the chain behind a conclusion, and renders them. The two controls change only *how much is
shown* (depth, whether gaps are drawn as dashed edges), never the rule that decides what qualifies;
that stays in the policy object on the server.
*/

import { useState } from "react";

import { Chain, fetchChain, fetchPersonPage, PersonPage, scanConflicts, SweepReport } from "../lib/api";
import { livingWords, redactionNote } from "../lib/living-wording";
import { reportUrl } from "../lib/report-links";
import { identityLine } from "../lib/tree-format";
import { ChainPanel } from "../components/chain-panel";
import { ConflictsPanel } from "../components/conflicts-panel";
import { TimelinePanel } from "../components/timeline-panel";
import { TreePanel } from "../components/tree-panel";

export function PersonPageView() {
  const [personId, setPersonId] = useState("");
  const [generations, setGenerations] = useState(5);
  const [showGaps, setShowGaps] = useState(false);
  const [page, setPage] = useState<PersonPage | null>(null);
  const [chain, setChain] = useState<Chain | null>(null);
  const [chainError, setChainError] = useState("");
  const [sweep, setSweep] = useState<SweepReport | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(id: string, depth: number, gaps: boolean) {
    setBusy(true);
    setError("");
    // A chain is a read of one page's snapshot: keeping it open across a reload would show a chain
    // assembled from a tree the reader no longer has.
    setChain(null);
    setChainError("");
    setSweep(null);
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

  // The sweep is a write, so it happens only when the researcher asks (ADR-021): the page reads,
  // the server files. After it, the page is re-read so the panel shows what the server now holds.
  async function sweepRecords(id: string) {
    setBusy(true);
    setError("");
    try {
      const report = await scanConflicts(id);
      setPage(await fetchPersonPage(id, generations, showGaps));
      setSweep(report);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "the sweep could not be run");
    } finally {
      setBusy(false);
    }
  }

  async function openChain(claimId: string) {
    setChainError("");
    try {
      setChain(await fetchChain(claimId));
    } catch (cause) {
      setChain(null);
      setChainError(cause instanceof Error ? cause.message : "the chain could not be read");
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
          <p className="living-status">{livingWords(page.living)}</p>
          {redactionNote(page.living) !== "" && (
            <p className="living-note">{redactionNote(page.living)}</p>
          )}
          <p className="report-link">
            <a href={reportUrl(page.person.id)} rel="noopener">
              Print this person's report
            </a>
            — the same page `gpro report person {page.person.id}` writes
          </p>
          <TreePanel tree={page.tree} onOpenChain={openChain} />
          <TimelinePanel timeline={page.timeline} onOpenChain={openChain} />
          <ConflictsPanel conflicts={page.conflicts} report={sweep} onScan={() => sweepRecords(page.person.id)} />
          {chainError !== "" && <p className="error">{chainError}</p>}
          {chain !== null && <ChainPanel chain={chain} />}
        </>
      )}
    </section>
  );
}
