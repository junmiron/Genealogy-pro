/** Research questions: an evidence package and the plan behind it (M4; ADR-034).

Two things are shown that a usual search box hides, and both are the point of the milestone:

* what the answer cost — how many tokens the package used against the budget it was cut to, and how
  many items the budget left out, because a list that looks complete when it is not is how a
  researcher ends up citing an archive they never actually saw;
* whether the system will answer at all. A refusal is rendered as an answer in plain language, not
  as an error, because "nothing here is strong enough to conclude from" is the system being honest
  (SPEC §6 rule 1).

The view fetches and renders. Scoring, packing, the score floor and the refusal decision all live in
the retrieval engine, and `gpro retrieval query` shows the same numbers from the same call.
*/

import { FormEvent, useState } from "react";

import {
  ApiError,
  GraphragPackage,
  planResearch,
  queryGraphrag,
  ResearchPlan,
  RetrievalOptions,
} from "../lib/api";
import { useLocale, type MessageKey } from "../lib/i18n";

/** What the plan asks for, in the words a researcher uses rather than the schema's. */
const KIND_LABELS: Record<string, MessageKey> = {
  source: "research.kind.source",
  evidence_extract: "research.kind.evidence",
  claim: "research.kind.claim",
  proof_argument: "research.kind.proof",
};

/** The evidence package as the engine decided it — including the case where it declined to answer. */
export function EvidencePackage({ pkg }: { pkg: GraphragPackage }) {
  const { t } = useLocale();
  return (
    <div className="research-package" aria-live="polite">
      {pkg.refusal_reason ? (
        <p className="research-refusal" role="status">
          {t("research.refusal", { reason: pkg.refusal_reason })}
        </p>
      ) : (
        <p>
          {t("research.tokens", {
            count: pkg.results.length,
            used: pkg.token_count,
            budget: pkg.token_budget,
          })}
        </p>
      )}

      {/* Stated even when the count is zero: "nothing was left out" is a claim the researcher can
          act on, and its absence would leave them guessing whether this list is the whole archive. */}
      <p className="caveat">
        {t("research.omitted", {
          count: pkg.omitted_evidence.count,
          reason: pkg.omitted_evidence.reason ? ` (${pkg.omitted_evidence.reason})` : "",
        })}
      </p>

      {pkg.results.map((item) => (
        <article className="research-item" key={`${item.kind}-${item.id}`}>
          <h3>{item.title ?? item.id}</h3>
          {item.text && <blockquote>{item.text}</blockquote>}
          <p className="caveat">
            {item.kind === "source" ? t("research.kind.source") : t("research.kind.evidence")} ·{" "}
            {t("research.score")} {item.score.toFixed(2)}
          </p>
          {item.citation && <code>{item.citation}</code>}
        </article>
      ))}
    </div>
  );
}

/** The plan, and the gap between what it asks for and what the corpus delivered for it. */
export function PlanSection({ plan }: { plan: ResearchPlan }) {
  const { t } = useLocale();
  const describe = (kind: string) => (KIND_LABELS[kind] ? t(KIND_LABELS[kind]) : kind);
  return (
    <div className="research-plan" aria-live="polite">
      <h3>{t("research.planTitle", { question: plan.question })}</h3>
      <p className="queue-note">{t("research.planNote", { count: plan.tasks.length })}</p>
      <ol className="plan-tasks">
        {plan.tasks.map((task) => (
          <li key={task.id}>
            {task.description}
            <span className="caveat">
              {" "}
              {t("research.taskMeta", {
                type: describe(task.evidence_type ?? ""),
                priority: task.priority,
                status: task.status,
              })}
            </span>
          </li>
        ))}
      </ol>
      <dl className="plan-gaps">
        <dt>{t("research.found")}</dt>
        <dd>
          {plan.observed_evidence.length > 0
            ? plan.observed_evidence.map(describe).join(", ")
            : t("research.nothingYet")}
        </dd>
        <dt>{t("research.missing")}</dt>
        <dd>
          {plan.gap_report.missing.length > 0
            ? plan.gap_report.missing.map(describe).join(", ")
            : t("research.nothingMissing")}
        </dd>
      </dl>
      <p className="caveat">{t("research.missingNote")}</p>
    </div>
  );
}

export function Research() {
  const { t } = useLocale();
  const [question, setQuestion] = useState("");
  const [tokenBudget, setTokenBudget] = useState(800);
  const [useEmbeddings, setUseEmbeddings] = useState(true);
  const [pkg, setPkg] = useState<GraphragPackage | null>(null);
  const [plan, setPlan] = useState<ResearchPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function message(exc: unknown): string {
    return exc instanceof ApiError ? exc.message : String(exc);
  }

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    // One form, two buttons: both get the browser's own validation and both are reachable by
    // keyboard, which two separate forms (one with no input of its own) would quietly cost.
    // The button that was pressed is the event's submitter, and only the submitter: `new
    // FormData(form)` deliberately leaves submit buttons out, so reading "action" from a FormData
    // reads as null and every question silently runs the planner instead of the search.
    // React types a submit event's nativeEvent as the base `Event`, which has no submitter; the
    // DOM event underneath it is a SubmitEvent, and that is where the pressed button lives.
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const asks = submitter?.getAttribute("value") !== "plan";
    setBusy(true);
    setError(null);
    try {
      if (asks) {
        const options: RetrievalOptions = { use_embeddings: useEmbeddings };
        if (tokenBudget > 0) options.token_budget = tokenBudget;
        setPkg(await queryGraphrag(text, options));
        setPlan(null);
      } else {
        setPlan(await planResearch(text));
      }
    } catch (exc) {
      setError(message(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="research" aria-labelledby="research-title">
      <h2 id="research-title">{t("research.title")}</h2>
      <p className="queue-note">{t("research.note")}</p>

      <form onSubmit={submit}>
        <label>
          {t("research.question")}
          <input
            name="question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder={t("research.questionPlaceholder")}
            required
          />
        </label>
        <label>
          {t("research.tokenBudget")}
          <input
            type="number"
            min={0}
            step={50}
            value={tokenBudget}
            onChange={(event) => setTokenBudget(Number(event.target.value))}
          />
        </label>
        <label className="research-toggle">
          {t("research.useEmbeddings")}
          <input
            type="checkbox"
            checked={useEmbeddings}
            onChange={(event) => setUseEmbeddings(event.target.checked)}
          />
        </label>
        <button type="submit" name="action" value="search" disabled={busy}>
          {busy ? t("research.working") : t("research.search")}
        </button>
        <button type="submit" name="action" value="plan" disabled={busy}>
          {t("research.plan")}
        </button>
      </form>

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {pkg && <EvidencePackage pkg={pkg} />}
      {plan && <PlanSection plan={plan} />}
    </section>
  );
}
