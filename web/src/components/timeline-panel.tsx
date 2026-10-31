/** One person's chronology (Task 1.13; SPEC §4), with each line opening its chain (Task 1.14).

Three lists, deliberately separate. The line itself only carries conclusions the evidence supports;
conclusions with no date are named next to it rather than dropped, and rejected ones are shown
beside it so a reader can see what was decided against and why the date is not on the line.

Every line is a button. Clicking it asks the server for that conclusion's chain and shows it: the
browser never decides whether a line is proven, it only displays the verdict the gate already
computed (SPEC §6 rule 5, ADR-019).
*/

import { Timeline } from "../lib/api";
import { timelineLabel } from "../lib/tree-format";

export function TimelinePanel({
  timeline,
  onOpenChain,
}: {
  timeline: Timeline;
  onOpenChain: (claimId: string) => void;
}) {
  return (
    <section className="timeline">
      <h2>Chronology</h2>

      {timeline.entries.length === 0 && <p className="empty">no dated conclusion for this person yet</p>}

      <ol>
        {timeline.entries.map((entry) => (
          <li key={entry.claim_id}>
            <button type="button" onClick={() => onOpenChain(entry.claim_id)}>
              {timelineLabel(entry)}
            </button>
          </li>
        ))}
      </ol>

      {timeline.undated.length > 0 && (
        <div className="undated">
          <strong>no date on these:</strong>
          <ul>
            {timeline.undated.map((entry) => (
              <li key={entry.claim_id}>
                <button type="button" onClick={() => onOpenChain(entry.claim_id)}>
                  {timelineLabel(entry)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {timeline.rejected.length > 0 && (
        <div className="rejected">
          <strong>decided against, not on the line:</strong>
          <ul>
            {timeline.rejected.map((entry) => (
              <li key={entry.claim_id}>
                <button type="button" onClick={() => onOpenChain(entry.claim_id)}>
                  {timelineLabel(entry)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="witness-count">
        {`${timeline.witness_count} distinct ${timeline.witness_count === 1 ? "extract" : "extracts"} behind the chronology`}
      </p>
    </section>
  );
}
