/** One conclusion's evidence chain, opened from the chronology (Task 1.14; SPEC §1 story 5, §9).

The panel is a rendering, not a judgement. It shows the verdict the server computed, the gate
conditions that failed, the legs that are missing, and the arithmetic in points. It never ranks an
extract, never infers a probability, and never hides a leg that the read did not find — SPEC §4
requires absence to be named, and ADR-020 requires it to be named beside the verdict rather than
inside it.
*/

import type { Chain } from "../lib/api";
import { argumentUrl } from "../lib/report-links";
import {
  calculationLines,
  conditionLines,
  conflictLine,
  gapLines,
  mediaLine,
  trailLines,
  verdictLine,
  witnessLine,
} from "../lib/chain-format";

export function ChainPanel({ chain }: { chain: Chain }) {
  return (
    <section className="chain">
      <h3>Why this conclusion holds</h3>
      <p className="chain-verdict">{verdictLine(chain)}</p>
      <p className="report-link">
        <a href={argumentUrl(chain.claim_id)} rel="noopener">
          Print this argument
        </a>
        — the same page `gpro report argument {chain.claim_id}` writes
      </p>

      <div className="chain-gate">
        <h4>The proof gate (SPEC §5)</h4>
        <ul>
          {conditionLines(chain).map((condition) => (
            <li key={condition}>{condition}</li>
          ))}
        </ul>
      </div>

      <div className="chain-witnesses">
        <h4>
          {chain.witnesses.length} extract{chain.witnesses.length === 1 ? "" : "s"}, from{" "}
          {new Set(chain.witnesses.map((witness) => witness.source_id)).size} source
          {new Set(chain.witnesses.map((witness) => witness.source_id)).size === 1 ? "" : "s"}
        </h4>
        {chain.witnesses.length === 0 && <p>No extract is quoted for this conclusion.</p>}
        <ul>
          {chain.witnesses.map((witness) => (
            <li key={witness.evidence_id}>{witnessLine(witness)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-media">
        <h4>Media and its transcription</h4>
        {chain.media.length === 0 && <p>No scan, photograph or pdf is attached to this conclusion.</p>}
        <ul>
          {chain.media.map((media) => (
            <li key={media.media_id}>{mediaLine(media)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-conflicts">
        <h4>Disagreements</h4>
        {chain.conflicts.length === 0 && <p>No disagreement was recorded about this conclusion.</p>}
        <ul>
          {chain.conflicts.map((conflict) => (
            <li key={conflict.contradiction_id}>{conflictLine(conflict)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-calculation">
        <h4>The calculation</h4>
        <ul>
          {calculationLines(chain).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>

      <div className="chain-trail">
        <h4>The reasoning path</h4>
        <ol>
          {trailLines(chain).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
      </div>

      <div className="chain-gaps">
        <h4>Legs this chain does not have</h4>
        <ul>
          {gapLines(chain).map((gap) => (
            <li key={gap}>{gap}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
