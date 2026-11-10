/** The dashboard (Task 1.17; SPEC §14 acceptance 1a, §9).

It shows one thing first: source coverage. Not a person count — the observed MyHeritage tree has 35
people and 4 of them are sourced, so a count would read as progress where there is none. Everything
below the headline is the ranked list of who is missing what and the cheapest step for each, all of
it read from live rows: a report frozen at import time would keep claiming coverage for a source
somebody retired (SPEC §6 rule 4).

The view fetches and renders. It computes nothing, and there is no percentage in it anywhere.
*/

import { useEffect, useState } from "react";

import { Coverage, fetchCoverage } from "../lib/api";
import { CoveragePanel } from "../components/coverage-panel";

export function Dashboard() {
  const [coverage, setCoverage] = useState<Coverage | null>(null);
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
  }, []);

  return (
    <section className="dashboard">
      {busy && <p>Reading the database…</p>}
      {error !== "" && <p className="dashboard-error">{error}</p>}
      {!busy && error === "" && <CoveragePanel coverage={coverage} />}
    </section>
  );
}
