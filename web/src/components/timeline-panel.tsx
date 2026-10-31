/** One person's chronology (Task 1.13; SPEC §4).

Three lists, deliberately separate. The line itself only carries conclusions the evidence supports;
conclusions with no date are named next to it rather than dropped, and rejected ones are shown
beside it so a reader can see what was decided against and why the date is not on the line.
*/

import { Timeline } from "../lib/api";
import { timelineLabel } from "../lib/tree-format";

export function TimelinePanel({ timeline }: { timeline: Timeline }) {
  return (
    <section className="timeline">
      <h2>Chronology</h2>

      {timeline.entries.length === 0 && <p className="empty">no dated conclusion for this person yet</p>}

      <ol>
        {timeline.entries.map((entry) => (
          <li key={entry.claim_id}>{timelineLabel(entry)}</li>
        ))}
      </ol>

      {timeline.undated.length > 0 && (
        <p className="undated">
          <strong>no date on these:</strong> {timeline.undated.map((entry) => timelineLabel(entry)).join("; ")}
        </p>
      )}

      {timeline.rejected.length > 0 && (
        <p className="rejected">
          <strong>decided against, not on the line:</strong>{" "}
          {timeline.rejected.map((entry) => timelineLabel(entry)).join("; ")}
        </p>
      )}

      <p className="witness-count">
        {`${timeline.witness_count} distinct ${timeline.witness_count === 1 ? "extract" : "extracts"} behind the chronology`}
      </p>
    </section>
  );
}
