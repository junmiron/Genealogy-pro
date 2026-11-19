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

/** What the plan asks for, in the words a researcher uses rather than the schema's. */
const KIND_LABELS: Record<string, string> = {
  source: "a source (a document)",
  evidence_extract: "an evidence extract (a quotation)",
  claim: "a claim (your hypothesis, written down)",
  proof_argument: "a proof argument (your reasoning, written down)",
};

function describe(kind: string): string {
  return KIND_LABELS[kind] ?? kind;
}

/** The evidence package as the engine decided it — including the case where it declined to answer. */
export function EvidencePackage({ pkg }: { pkg: GraphragPackage }) {
  return (
    <div className="research-package" aria-live="polite">
      {pkg.refusal_reason ? (
        <p className="research-refusal" role="status">
          It will not answer this question from this corpus: {pkg.refusal_reason}
        </p>
      ) : (
        <p>
          {pkg.results.length} evidence item(s); {pkg.token_count} of {pkg.token_budget} tokens used.
        </p>
      )}

      {/* Stated even when the count is zero: "nothing was left out" is a claim the researcher can
          act on, and its absence would leave them guessing whether this list is the whole archive. */}
      <p className="caveat">
        Left out by the budget: {pkg.omitted_evidence.count}
        {pkg.omitted_evidence.reason ? ` (${pkg.omitted_evidence.reason})` : ""}. This list is not
        the whole archive.
      </p>

      {pkg.results.map((item) => (
        <article className="research-item" key={`${item.kind}-${item.id}`}>
          <h3>{item.title ?? item.id}</h3>
          {item.text && <blockquote>{item.text}</blockquote>}
          <p className="caveat">
            {item.kind === "source" ? "source record" : "evidence extract"} · score{" "}
            {item.score.toFixed(2)}
          </p>
          {item.citation && <code>{item.citation}</code>}
        </article>
      ))}
    </div>
  );
}

/** The plan, and the gap between what it asks for and what the corpus delivered for it. */
export function PlanSection({ plan }: { plan: ResearchPlan }) {
  return (
    <div className="research-plan" aria-live="polite">
      <h3>Plan for “{plan.question}”</h3>
      <p className="queue-note">
        {plan.tasks.length} task(s), in the order the rules put them. The same question over the same
        database gives the same plan, which is what makes it resumable.
      </p>
      <ol className="plan-tasks">
        {plan.tasks.map((task) => (
          <li key={task.id}>
            {task.description}
            <span className="caveat">
              {" "}
              · needs {describe(task.evidence_type ?? "")} · priority {task.priority} ·{" "}
              {task.status}
            </span>
          </li>
        ))}
      </ol>
      <dl className="plan-gaps">
        <dt>Found in the corpus</dt>
        <dd>
          {plan.observed_evidence.length > 0
            ? plan.observed_evidence.map(describe).join(", ")
            : "nothing yet"}
        </dd>
        <dt>Still missing</dt>
        <dd>
          {plan.gap_report.missing.length > 0
            ? plan.gap_report.missing.map(describe).join(", ")
            : "nothing the plan asked for is missing"}
        </dd>
      </dl>
      <p className="caveat">
        “Still missing” is measured against what a search for this question returned, not against the
        plan’s own task list — and a claim or a proof argument stays missing until you write it down.
      </p>
    </div>
  );
}

export function Research() {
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
      <h2 id="research-title">Research question</h2>
      <p className="queue-note">
        Ask in words. The archive answers with the evidence it can stand behind, what that answer
        cost, and — when it will not answer — why.
      </p>

      <form onSubmit={submit}>
        <label>
          Question
          <input
            name="question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Who witnessed the baptism of Xoan in 1884?"
            required
          />
        </label>
        <label>
          Token budget
          <input
            type="number"
            min={0}
            step={50}
            value={tokenBudget}
            onChange={(event) => setTokenBudget(Number(event.target.value))}
          />
        </label>
        <label className="research-toggle">
          Also search by meaning
          <input
            type="checkbox"
            checked={useEmbeddings}
            onChange={(event) => setUseEmbeddings(event.target.checked)}
          />
        </label>
        <button type="submit" name="action" value="search" disabled={busy}>
          {busy ? "Working…" : "Search the archive"}
        </button>
        <button type="submit" name="action" value="plan" disabled={busy}>
          Plan this question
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
