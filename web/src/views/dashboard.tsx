/** The dashboard (Task 1.17, Task 1.22; SPEC §14 acceptance 1a and 7, §9).

It shows one thing first: source coverage. Not a person count - the observed MyHeritage tree has 35
people and 4 of them are sourced, so a count would read as progress where there is none. Everything
below the headline is the ranked list of who is missing what and the cheapest step for each, all of
it read from live rows: a report frozen at import time would keep claiming coverage for a source
somebody retired (SPEC §6 rule 4).

The view fetches and renders. It computes nothing, and there is no percentage in it anywhere.
*/

import { useEffect, useState } from "react";

import { AiStatus, Coverage } from "../lib/api";
import { LOCALES, useLocale, type MessageKey } from "../lib/i18n";
import { workspaceStore } from "../lib/use-workspace";
import { readAiStatus, readCoverage } from "../lib/workspace-reads";
import type { PersonRef } from "../lib/workspace-store";
import { AiStatusPanel } from "../components/ai-status";
import { CoveragePanel } from "../components/coverage-panel";

/** The locale override: the one control that writes `gp.locale`. */
export function LocaleSwitch() {
  const { locale, setLocale, t } = useLocale();
  return (
    <fieldset className="locale-switch">
      <legend>{t("locale.heading")}</legend>
      {LOCALES.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={locale === option}
          onClick={() => setLocale(option)}
        >
          {t(option === "es" ? "locale.es" : "locale.en")}
        </button>
      ))}
    </fieldset>
  );
}

interface DashboardProps {
  person?: PersonRef | null;
  onSelectSection?: (section: string) => void;
  onOpenPersonPage?: (personId: string) => void;
}

interface WorkflowStep {
  section: string;
  title: MessageKey;
  description: MessageKey;
}

const WORKFLOW_STEPS: readonly WorkflowStep[] = [
  { section: "review", title: "workflow.step.review", description: "workflow.step.reviewDesc" },
  { section: "ingest", title: "workflow.step.ingest", description: "workflow.step.ingestDesc" },
  { section: "coherence", title: "workflow.step.coherence", description: "workflow.step.coherenceDesc" },
  { section: "tree", title: "workflow.step.tree", description: "workflow.step.treeDesc" },
];

function ResearchWorkflow({
  coverage,
  person,
  onSelectSection,
  onOpenPersonPage,
}: {
  coverage: Coverage | null;
  person?: PersonRef | null;
  onSelectSection?: (section: string) => void;
  onOpenPersonPage?: (personId: string) => void;
}) {
  const { t } = useLocale();
  return (
    <section className="workflow-guide" aria-labelledby="workflow-title">
      <div className="workflow-head">
        <div>
          <h2 id="workflow-title">{t("workflow.title")}</h2>
          <p>{t("workflow.subtitle")}</p>
        </div>
        {coverage && coverage.people_with_gaps > 0 && (
          <span className="stat-chip stat-chip-warn">
            {t("workflow.gapsSummary", { count: coverage.people_with_gaps })}
          </span>
        )}
      </div>

      <div className="workflow-grid">
        {WORKFLOW_STEPS.map((step) => (
          <article className="workflow-card" key={step.section}>
            <h3>{t(step.title)}</h3>
            <p>{t(step.description)}</p>
            <button
              type="button"
              className="btn-tool-link"
              disabled={!onSelectSection}
              onClick={() => onSelectSection?.(step.section)}
            >
              {t("workflow.open")}
            </button>
          </article>
        ))}
      </div>

      {person && (
        <div className="workflow-person">
          <h3>{t("workflow.personActions", { name: person.label })}</h3>
          <div className="workflow-person-actions">
            <button
              type="button"
              className="btn-tool-link"
              disabled={!onSelectSection}
              onClick={() => onSelectSection?.("timeline")}
            >
              {t("workflow.personTimeline")}
            </button>
            <button
              type="button"
              className="btn-tool-link"
              disabled={!onSelectSection}
              onClick={() => onSelectSection?.("world-map")}
            >
              {t("workflow.personMap")}
            </button>
            <button
              type="button"
              className="btn-tool-link"
              disabled={!onSelectSection}
              onClick={() => onSelectSection?.("deep-research")}
            >
              {t("workflow.personResearch")}
            </button>
            <button
              type="button"
              className="btn-tool-link btn-tool-primary"
              disabled={!onOpenPersonPage}
              onClick={() => onOpenPersonPage?.(person.id)}
            >
              {t("workflow.personProfile")}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

export function Dashboard({ person, onSelectSection, onOpenPersonPage }: DashboardProps = {}) {
  const { t } = useLocale();
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    readCoverage(workspaceStore)
      .then((report) => {
        setCoverage(report);
        setError("");
      })
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : t("dashboard.coverageError"));
      })
      .finally(() => setBusy(false));

    // A separate read on purpose: a model server that is down is a fact about the AI panel, not a
    // reason the coverage report cannot be read (SPEC §14 acceptance 7).
    readAiStatus(workspaceStore)
      .then((report) => setAi(report))
      .catch(() => setAi(null));
  }, []);

  return (
    <section className="dashboard">
      <LocaleSwitch />
      {busy && <p>{t("dashboard.reading")}</p>}
      {error !== "" && <p className="dashboard-error">{error}</p>}
      {!busy && error === "" && (
        <>
          <ResearchWorkflow
            coverage={coverage}
            person={person}
            onSelectSection={onSelectSection}
            onOpenPersonPage={onOpenPersonPage}
          />
          <CoveragePanel coverage={coverage} />
        </>
      )}
      <AiStatusPanel status={ai} />
    </section>
  );
}
