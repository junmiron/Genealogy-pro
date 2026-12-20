/** One conclusion's evidence chain, opened from the chronology (Task 1.14; SPEC §1 story 5, §9).

The panel is a rendering, not a judgement. It shows the verdict the server computed, the gate
conditions that failed, the legs that are missing, and the arithmetic in points. It never ranks an
extract, never infers a probability, and never hides a leg that the read did not find — SPEC §4
requires absence to be named, and ADR-020 requires it to be named beside the verdict rather than
inside it.
*/

import type { Chain } from "../lib/api";
import { useLocale } from "../lib/i18n";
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
  const { t, locale } = useLocale();
  const sourceCount = new Set(chain.witnesses.map((witness) => witness.source_id)).size;

  return (
    <section className="chain">
      <h3>{t("chain.title")}</h3>
      <p className="chain-verdict">{verdictLine(chain, locale)}</p>
      <p className="report-link">
        <a href={argumentUrl(chain.claim_id)} rel="noopener">
          {t("chain.print")}
        </a>{" "}
        {t("chain.printNote", { claimId: chain.claim_id })}
      </p>

      <div className="chain-gate">
        <h4>{t("chain.gateTitle")}</h4>
        <ul>
          {conditionLines(chain, locale).map((condition) => (
            <li key={condition}>{condition}</li>
          ))}
        </ul>
      </div>

      <div className="chain-witnesses">
        <h4>
          {chain.witnesses.length === 1
            ? t("chain.extractOne")
            : t("chain.extractMany", { count: chain.witnesses.length })}
          ,{" "}
          {sourceCount === 1 ? t("chain.sourceOne") : t("chain.sourceMany", { count: sourceCount })}
        </h4>
        {chain.witnesses.length === 0 && <p>{t("chain.noWitness")}</p>}
        <ul>
          {chain.witnesses.map((witness) => (
            <li key={witness.evidence_id}>{witnessLine(witness, locale)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-media">
        <h4>{t("chain.mediaTitle")}</h4>
        {chain.media.length === 0 && <p>{t("chain.noMedia")}</p>}
        <ul>
          {chain.media.map((media) => (
            <li key={media.media_id}>{mediaLine(media, locale)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-conflicts">
        <h4>{t("chain.conflictsTitle")}</h4>
        {chain.conflicts.length === 0 && <p>{t("chain.noConflicts")}</p>}
        <ul>
          {chain.conflicts.map((conflict) => (
            <li key={conflict.contradiction_id}>{conflictLine(conflict, locale)}</li>
          ))}
        </ul>
      </div>

      <div className="chain-calculation">
        <h4>{t("chain.calculationTitle")}</h4>
        <ul>
          {calculationLines(chain, locale).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>

      <div className="chain-trail">
        <h4>{t("chain.trailTitle")}</h4>
        <ol>
          {trailLines(chain, locale).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
      </div>

      <div className="chain-gaps">
        <h4>{t("chain.gapsTitle")}</h4>
        <ul>
          {gapLines(chain, locale).map((gap) => (
            <li key={gap}>{gap}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
