import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import "./styles.css";
import { ErrorBanner } from "./components/error-banner";
import { ErrorBoundary } from "./components/error-boundary";
import { PersonCombobox } from "./components/person-combobox";
import { AiSetupDialog } from "./components/setup-wizard";
import { WorkspaceHeader } from "./components/workspace-header";
import { AiStatus, fetchSetupStatus, type SetupChoice, type SetupStatus } from "./lib/api";
import { LocaleProvider, useLocale } from "./lib/i18n";
import { destinationOf, formatRoute, parseRoute } from "./lib/routes";
import { useWorkspace, workspaceStore } from "./lib/use-workspace";
import { readAiStatus, readPeople } from "./lib/workspace-reads";
import type { PersonRef, Route } from "./lib/workspace-store";
import { DestinationRouter } from "./views/destination-router";

/** Navigate: push a route into the hash, or replace it for context updates. */
function go(route: Route, replace = false) {
  const url = formatRoute(route);
  if (replace) {
    window.history.replaceState(null, "", url);
    workspaceStore.dispatch({ type: "navigate", route });
  } else if (window.location.hash !== url) {
    window.location.hash = url;
  } else {
    workspaceStore.dispatch({ type: "navigate", route });
  }
}

export function App() {
  const { route, person, recentPersons } = useWorkspace();
  const { t } = useLocale();
  const [people, setPeople] = useState<PersonRef[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [loadError, setLoadError] = useState("");
  const [dataEpoch, setDataEpoch] = useState(0);
  const [setupStatus, setSetupStatus] = useState<SetupStatus | null>(null);
  const [setupChecked, setSetupChecked] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(false);

  // One read at startup decides whether the first-run wizard replaces the workspace.
  useEffect(() => {
    let cancelled = false;
    fetchSetupStatus()
      .then((status) => {
        if (cancelled) return;
        setSetupStatus(status);
        setWizardOpen(status.needs_setup);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setSetupChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function handleSetupComplete(choice: SetupChoice) {
    setSetupStatus((prev) =>
      prev ? { ...prev, setup_choice: choice, needs_setup: false } : prev
    );
    workspaceStore.dispatch({ type: "invalidate", prefix: "ai-status" });
  }

  // The URL owns the route: hashchange covers clicks, reload and back/forward.
  useEffect(() => {
    const sync = () =>
      workspaceStore.dispatch({ type: "navigate", route: parseRoute(window.location.hash) });
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  useEffect(() => {
    readAiStatus(workspaceStore)
      .then((status) => setAiStatus(status))
      .catch((cause) => {
        setAiStatus(null);
        setLoadError(
          cause instanceof Error ? cause.message : t("shell.aiError")
        );
      });
  }, []);

  // One people directory for the whole shell, loaded from the person directory resource - never
  // from coverage, which is a filtered reporting read.
  useEffect(() => {
    let cancelled = false;
    readPeople(workspaceStore)
      .then((entries) => {
        if (!cancelled) setPeople(entries);
      })
      .catch((cause) => {
        if (!cancelled) {
          setLoadError(cause instanceof Error ? cause.message : t("shell.treeError"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [dataEpoch, t]);

  // The shared person context follows the person route, resolving its label from the directory.
  useEffect(() => {
    if (route.kind !== "person" || route.personId === "") return;
    const label = people.find((entry) => entry.id === route.personId)?.label ?? route.personId;
    workspaceStore.dispatch({ type: "selectPerson", person: { id: route.personId, label } });
  }, [route, people]);

  // Keep the shared context valid when the active tree changes, and give every section route a
  // usable selected person as soon as the directory arrives.
  useEffect(() => {
    if (people.length === 0) return;
    if (person && !people.some((entry) => entry.id === person.id)) {
      workspaceStore.dispatch({ type: "clearPerson" });
      return;
    }
    if (!person && route.kind === "section") {
      workspaceStore.dispatch({ type: "selectPerson", person: people[0] });
    }
  }, [people, person, route.kind]);

  const activeTab =
    route.kind === "person" ? "person" : route.kind === "claim" ? "claim" : route.section;

  /** Drop cached reads and remount the content so every mounted panel refetches in place.
   *  Replaces the full page reload; the route and the header survive. */
  function refreshWorkspace() {
    for (const prefix of [
      "people",
      "tree:",
      "coverage:",
      "person:",
      "review:",
      "packs:",
      "ai-status",
    ]) {
      workspaceStore.dispatch({ type: "invalidate", prefix });
    }
    setDataEpoch((epoch) => epoch + 1);
  }

  function handleSelectTab(sectionId: string) {
    if (sectionId === "person") {
      go({ kind: "person", personId: workspaceStore.getState().person?.id ?? "" });
      return;
    }
    go({ kind: "section", destination: destinationOf(sectionId), section: sectionId });
  }

  function handleOpenPersonPage(personId: string) {
    go({ kind: "person", personId });
  }

  /** Choosing a person in the search updates the shared context without leaving the current
   *  research view; on the person route it moves to the chosen person's page. */
  function handleSelectPerson(next: PersonRef) {
    workspaceStore.dispatch({ type: "selectPerson", person: next });
    if (route.kind === "person") {
      go({ kind: "person", personId: next.id });
    }
  }

  const needsFirstRun = setupStatus?.needs_setup === true;
  const showWorkspace = setupChecked && !(wizardOpen && needsFirstRun);

  return (
    <div className="shell">
      <a className="skip-link" href="#workspace-main">
        {t("shell.skipToContent")}
      </a>
      <ErrorBanner message={loadError} />
      <AiSetupDialog
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onComplete={handleSetupComplete}
      />
      {showWorkspace && (
        <>
          <ErrorBoundary fallbackTitle={t("shell.headerBoundaryTitle")}>
            <WorkspaceHeader
              activeTab={activeTab}
              onSelectTab={handleSelectTab}
              onTreeChanged={refreshWorkspace}
            />
          </ErrorBoundary>

          <main id="workspace-main" className="workspace-main" tabIndex={-1}>
            <div className="workspace-context-bar">
              <span className="context-bar-label">{t("person.contextLabel")}</span>
              <PersonCombobox
                people={people}
                recentPersons={recentPersons}
                value={person}
                onSelect={handleSelectPerson}
                onOpen={(next) => go({ kind: "person", personId: next.id })}
              />
            </div>

            <DestinationRouter
              key={dataEpoch}
              route={route}
              person={person}
              people={people}
              aiStatus={aiStatus}
              onOpenPersonPage={handleOpenPersonPage}
              onOpenChain={(claimId) => go({ kind: "claim", claimId })}
              onRefreshWorkspace={refreshWorkspace}
              onSelectSection={handleSelectTab}
              onAiStatusUpdated={(status) => {
                setAiStatus(status);
                workspaceStore.dispatch({ type: "setAiStatus", status });
              }}
            />
          </main>
        </>
      )}
    </div>
  );
}

const rootElement = document.getElementById("root");
if (rootElement) {
  createRoot(rootElement).render(
    <LocaleProvider>
      <App />
    </LocaleProvider>
  );
}
