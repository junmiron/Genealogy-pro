/** The tree, drawn as lines a person can read (Task 1.13; SPEC §4).

No line is drawn by this component. It renders what the server already decided: which edges qualify,
what band they earned, how many documents stand behind them, and which claims exist that the
evidence does not support. The dashed/undashed distinction is the server's `dashed` flag, not a
guess made here.
*/

import { Tree, TreeLink, UnprovenLink } from "../lib/api";
import { bandWords, contestedLines, edgeLabel, gapLabel, labelsOf, truncationNote } from "../lib/tree-format";

/** One line, one door: the edge itself opens the chain of the conclusion drawn there. When a line
 * merged several claims, the extra ones are still listed -- a chain is per conclusion, and hiding
 * the second claim would hide evidence (SPEC §4).
 */
function chainDoor(claims: string[], onOpenChain: (claimId: string) => void, label: string) {
  return (
    <>
      <button type="button" onClick={() => onOpenChain(claims[0])}>
        {label}
      </button>
      {claims.length > 1 && (
        <span className="more-chains">
          {claims.slice(1).map((claimId, index) => (
            <button type="button" key={claimId} onClick={() => onOpenChain(claimId)}>
              {`also claim ${index + 2}`}
            </button>
          ))}
        </span>
      )}
    </>
  );
}

export function TreePanel({ tree, onOpenChain }: { tree: Tree; onOpenChain: (claimId: string) => void }) {
  const labels = labelsOf(tree.nodes);

  return (
    <section className="tree">
      <p className="tree-floor">
        {`lines drawn at: ${bandWords(tree.band_floor)} or better · ${tree.generations} generations each way`}
      </p>

      {tree.truncated && <p className="truncated">{truncationNote(tree)}</p>}
      {tree.retired_endpoints.length > 0 && (
        <p className="retired">
          {`${tree.retired_endpoints.length} line(s) end in a retired record: ${tree.retired_endpoints.join(", ")}`}
        </p>
      )}

      {tree.nodes.map((node) => (
        <div key={node.person_id} className={`tree-node gen-${node.generation}`}>
          <span className="tree-name">{node.label}</span>
          <span className="tree-relation">{node.relation}</span>
          {node.birth_year !== null && <span className="tree-years">{node.birth_year}</span>}
          {node.contested && <span className="contested">contested parentage</span>}
          {node.caveat !== "" && <span className="caveat">{node.caveat}</span>}
        </div>
      ))}

      {tree.links.length === 0 && (
        <p className="empty">no lineage conclusion reaches this person yet</p>
      )}

      {tree.links.map((link: TreeLink) => (
        <p key={`${link.child_id}-${link.parent_id}`} className={link.dashed ? "edge dashed" : "edge"}>
          {chainDoor(link.claim_ids, onOpenChain, edgeLabel(link, labels))}
        </p>
      ))}

      {contestedLines(tree, labels).length > 0 && (
        <div className="contested-panel">
          <h3>Competing parentage</h3>
          <ul>
            {contestedLines(tree, labels).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}

      {tree.unproven.length > 0 && (
        <div className="gap-panel">
          <h3>Asserted but not supported by the evidence</h3>
          <ul>
            {tree.unproven.map((gap: UnprovenLink) => (
              <li key={`${gap.child_id}-${gap.parent_id}-${gap.reason_code}`}>
                {chainDoor(gap.claim_ids, onOpenChain, gapLabel(gap))}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
