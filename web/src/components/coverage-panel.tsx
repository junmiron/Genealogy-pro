/** The dashboard's first line: who is sourced, and who is missing what (Task 1.17; SPEC §14 acc. 1a).

This panel holds no rule. It prints the headline the server produced and the ranked list under it.
The one thing it does decide is how many rows to show, which is a layout choice, not a research one.

No percentage appears anywhere in it, and it never reports a person count as the headline: SPEC §10
bars presenting a score as a probability, and a coverage ratio dressed as a percentage is the same
number promising something it cannot promise.
*/

import type { Coverage } from "../lib/api";
import { adviceLines, gapCountLine, gapLine, headlineLine } from "../lib/coverage-format";

export function CoveragePanel({ coverage }: { coverage: Coverage | null }) {
  if (coverage === null) {
    return (
      <section className="coverage" aria-label="Source coverage">
        <h2>Source coverage</h2>
        <p>Nothing loaded yet — import a GEDCOM to see who is sourced.</p>
      </section>
    );
  }

  return (
    <section className="coverage" aria-label="Source coverage">
      <h2>{headlineLine(coverage)}</h2>
      <p className="coverage-count">{gapCountLine(coverage)}</p>

      {coverage.gaps.length === 0 && (
        <p>Every person in the database has a source, a birth date, a death record and a place.</p>
      )}

      <ul className="coverage-gaps">
        {coverage.gaps.map((gap) => (
          <li key={gap.person_id} className="coverage-gap">
            <p>{gapLine(gap)}</p>
            <ul className="coverage-advice">
              {adviceLines(gap).map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>

      {coverage.people_with_gaps > coverage.gaps.length && (
        <p className="coverage-more">
          {coverage.people_with_gaps - coverage.gaps.length} more not shown — run `gpro coverage`
          for all of them
        </p>
      )}
    </section>
  );
}
