/** The tree, drawn as lines a person can read (Task 1.13; SPEC §4).

No line is drawn by this component. It renders what the server already decided: which edges qualify,
what band they earned, how many documents stand behind them, and which claims exist that the
evidence does not support. The dashed/undashed distinction is the server's `dashed` flag, not a
guess made here.
*/

import { Tree, TreeLink, UnprovenLink } from "../lib/api";
import { useLocale } from "../lib/i18n";
import {
  bandWords,
  contestedLines,
  edgeLabel,
  gapLabel,
  labelsOf,
  relationLabel,
  truncationNote,
} from "../lib/tree-format";

/** One line, one door: the edge itself opens the chain of the conclusion drawn there. When a line
 * merged several claims, the extra ones are still listed -- a chain is per conclusion, and hiding
 * the second claim would hide evidence (SPEC §4).
 */
function chainDoor(
  claims: string[],
  onOpenChain: (claimId: string) => void,
  label: string,
  alsoClaim: (index: number) => string
) {
  return (
    <>
      <button type="button" onClick={() => onOpenChain(claims[0])}>
        {label}
      </button>
      {claims.length > 1 && (
        <span className="more-chains">
          {claims.slice(1).map((claimId, index) => (
            <button type="button" key={claimId} onClick={() => onOpenChain(claimId)}>
              {alsoClaim(index + 2)}
            </button>
          ))}
        </span>
      )}
    </>
  );
}

export function TreePanel({ tree, onOpenChain }: { tree: Tree; onOpenChain: (claimId: string) => void }) {
  const { t, locale } = useLocale();
  const labels = labelsOf(tree.nodes);

  return (
    <section className="tree">
      <p className="tree-floor">
        {t("treePanel.floor", {
          band: bandWords(tree.band_floor, locale),
          generations: tree.generations,
        })}
      </p>

      {tree.truncated && <p className="truncated">{truncationNote(tree, locale)}</p>}
      {tree.retired_endpoints.length > 0 && (
        <p className="retired">
          {t("treePanel.retired", {
            count: tree.retired_endpoints.length,
            ids: tree.retired_endpoints.join(", "),
          })}
        </p>
      )}

      {tree.nodes.map((node) => (
        <div key={node.person_id} className={`tree-node gen-${node.generation}`}>
          <span className="tree-name">{node.label}</span>
          <span className="tree-relation">{relationLabel(node.relation, locale)}</span>
          {node.birth_year !== null && <span className="tree-years">{node.birth_year}</span>}
          {node.contested && <span className="contested">{t("treePanel.contested")}</span>}
          {node.caveat !== "" && <span className="caveat">{node.caveat}</span>}
        </div>
      ))}

      {tree.links.length === 0 && <p className="empty">{t("treePanel.empty")}</p>}

      {tree.links.map((link: TreeLink) => (
        <p key={`${link.child_id}-${link.parent_id}`} className={link.dashed ? "edge dashed" : "edge"}>
          {chainDoor(link.claim_ids, onOpenChain, edgeLabel(link, labels, locale), (index) =>
            t("treePanel.alsoClaim", { index })
          )}
        </p>
      ))}

      {contestedLines(tree, labels).length > 0 && (
        <div className="contested-panel">
          <h3>{t("treePanel.competing")}</h3>
          <ul>
            {contestedLines(tree, labels).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}

      {tree.unproven.length > 0 && (
        <div className="gap-panel">
          <h3>{t("treePanel.unprovenTitle")}</h3>
          <ul>
            {tree.unproven.map((gap: UnprovenLink) => (
              <li key={`${gap.child_id}-${gap.parent_id}-${gap.reason_code}`}>
                {chainDoor(gap.claim_ids, onOpenChain, gapLabel(gap, locale), (index) =>
                  t("treePanel.alsoClaim", { index })
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
