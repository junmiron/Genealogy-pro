/** The dashboard (Task 1.17, Task 1.22; SPEC §14 acceptance 1a and 7, §9).

It shows one thing first: source coverage. Not a person count — the observed MyHeritage tree has 35
people and 4 of them are sourced, so a count would read as progress where there is none. Everything
below the headline is the ranked list of who is missing what and the cheapest step for each, all of
it read from live rows: a report frozen at import time would keep claiming coverage for a source
somebody retired (SPEC §6 rule 4).

The view fetches and renders. It computes nothing, and there is no percentage in it anywhere.
*/

import { useEffect, useState } from "react";

import { AiStatus, Coverage, fetchAiStatus, fetchCoverage } from "../lib/api";
import { AiStatusPanel } from "../components/ai-status";
import { CoveragePanel } from "../components/coverage-panel";

export function Dashboard() {
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    fetchCoverage()
      .then((report) => {
        setCoverage(report);
        setError("");
      })
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "the coverage report could not be read");
      })
      .finally(() => setBusy(false));

    // A separate fetch on purpose: a model server that is down is a fact about the AI panel, not a
    // reason the coverage report cannot be read (SPEC §14 acceptance 7).
    fetchAiStatus()
      .then((report) => setAi(report))
      .catch(() => setAi(null));
  }, []);

  return (
    <section className="dashboard">
      {busy && <p>Reading the database…</p>}
      {error !== "" && <p className="dashboard-error">{error}</p>}
      {!busy && error === "" && <CoveragePanel coverage={coverage} />}
      <AiStatusPanel status={ai} />
    </section>
  );
}
