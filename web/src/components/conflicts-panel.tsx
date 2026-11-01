/** The contradictions panel on a person page (Task 1.15; SPEC §9, §14 acceptance 5).

The panel renders what `load_conflicts` returned and nothing else: both sides, the severity word, and
whether the disagreement still blocks proof. The only action it offers is the sweep, which is a POST
to the server — the browser does not compare records in JavaScript, because two implementations of
the same comparison would drift, and SPEC §4's whole point is that a conflict is computed once.
*/

import type { Conflict, SweepReport } from "../lib/api";
import { conflictLine, outcomeLine, sideLine, sweepLine } from "../lib/conflict-format";

export function ConflictsPanel({
  conflicts,
  report,
  onScan,
}: {
  conflicts: Conflict[];
  report: SweepReport | null;
  onScan: () => void;
}) {
  const open = conflicts.filter((conflict) => !conflict.resolved);
  const settled = conflicts.filter((conflict) => conflict.resolved);

  return (
    <section className="conflicts">
      <h3>What disagrees</h3>
      {report !== null && <p className="conflicts-sweep">{sweepLine(report)}</p>}
      {conflicts.length === 0 && (
        <p>No disagreement is filed for this person. Run the sweep if the records look inconsistent.</p>
      )}

      <ul className="conflict-list">
        {open.map((conflict) => (
          <li key={conflict.id} className="conflict">
            <p className="conflict-head">{conflictLine(conflict)}</p>
            <ul className="conflict-sides">
              {conflict.sides.map((side) => (
                <li key={side.side}>{sideLine(side)}</li>
              ))}
            </ul>
            <p className="conflict-status">{outcomeLine(conflict)}</p>
          </li>
        ))}
      </ul>

      {settled.length > 0 && (
        <div className="conflict-settled">
          <h4>Already settled</h4>
          <ul>
            {settled.map((conflict) => (
              <li key={conflict.id}>
                {conflictLine(conflict)} — {outcomeLine(conflict)}
              </li>
            ))}
          </ul>
        </div>
      )}

      <button type="button" onClick={onScan}>
        Sweep this person&apos;s records
      </button>
    </section>
  );
}
