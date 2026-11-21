import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import "./styles.css";
import { ConsistencyPanel } from "./components/consistency-panel";
import { CustomSourcesPanel } from "./components/custom-sources-panel";
import { DeepResearchPanel } from "./components/deep-research-panel";
import { DocumentIngestPanel } from "./components/document-ingest-panel";
import { ErrorBoundary } from "./components/error-boundary";
import { LifeStoryTimeline } from "./components/life-story-timeline";
import { WorkspaceHeader } from "./components/workspace-header";
import { WorldMapStudio } from "./components/world-map-studio";
import { AiStatusPanel } from "./components/ai-status";
import { AiStatus, fetchAiStatus, fetchCoverage } from "./lib/api";
import { ArchiveDiscovery } from "./views/archive-discovery";
import { Dashboard } from "./views/dashboard";
import { IdentityQueue } from "./views/identity-queue";
import { PersonPageView } from "./views/person-page";
import { Research } from "./views/research";
import { ReviewQueue } from "./views/review-queue";
import { TreeStudio } from "./views/tree-studio";

export function App() {
  const [activeTab, setActiveTab] = useState("tree");
  const [knownPeople, setKnownPeople] = useState<{ id: string; label: string }[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);

  useEffect(() => {
    fetchCoverage(100)
      .then((cov) => {
        setKnownPeople(cov.gaps.map((g) => ({ id: g.person_id, label: g.label })));
      })
      .catch(() => {});

    fetchAiStatus()
      .then((st) => setAiStatus(st))
      .catch(() => setAiStatus(null));
  }, []);

  function handleSelectTab(tabId: string) {
    setActiveTab(tabId);
    const target = document.getElementById(`section-${tabId}`);
    if (target) {
      target.scrollIntoView({ behavior: "smooth" });
    }
  }

  function handleOpenPersonPage(personId: string) {
    setActiveTab("person");
    const personInput = document.querySelector<HTMLInputElement>(
      '.person-search input[type="text"]'
    );
    if (personInput) {
      personInput.value = personId;
      personInput.dispatchEvent(new Event("input", { bubbles: true }));
      const form = personInput.closest("form");
      if (form) {
        form.requestSubmit();
      }
    }
    const target = document.getElementById("section-person");
    if (target) {
      target.scrollIntoView({ behavior: "smooth" });
    }
  }

  return (
    <div className="shell">
      <ErrorBoundary fallbackTitle="Error al cargar la barra de navegación del árbol">
        <WorkspaceHeader
          activeTab={activeTab}
          onSelectTab={handleSelectTab}
          onTreeChanged={() => {
            // Re-render when active tree changes
            window.location.reload();
          }}
        />
      </ErrorBoundary>

      <ErrorBoundary fallbackTitle="Error al cargar el contenido del árbol">
        {/* Visual Tree Studio (Canvas & Node Inspector) */}
        <section id="section-tree" className="workspace-section">
          <TreeStudio
            onOpenPersonPage={handleOpenPersonPage}
            onOpenChain={(claimId) => {
              handleOpenPersonPage(claimId);
            }}
          />
        </section>

        {/* Biographical Life-Story Timeline (MyHeritage Style) */}
        <section id="section-timeline" className="workspace-section">
          <LifeStoryTimeline
            knownPeople={knownPeople}
            onOpenPersonPage={handleOpenPersonPage}
            onOpenTree={(_personId) => {
              handleSelectTab("tree");
            }}
          />
        </section>

        {/* World Map of Migrations and Lineages (MyHeritage Style) */}
        <section id="section-world-map" className="workspace-section">
          <WorldMapStudio
            knownPeople={knownPeople}
            onOpenPersonPage={handleOpenPersonPage}
            onOpenTimeline={(personId) => {
              handleOpenPersonPage(personId);
              handleSelectTab("timeline");
            }}
          />
        </section>

        {/* Consistency & Coherence Checker */}
        <section id="section-coherence" className="workspace-section">
          <ConsistencyPanel onSelectPerson={handleOpenPersonPage} />
        </section>

        {/* Phase 2: Deep Research Agent & Multi-Country Open Registers */}
        <section id="section-deep-research" className="workspace-section">
          <DeepResearchPanel knownPeople={knownPeople} />
        </section>

        {/* Phase 2: Local Document Ingest & VLM/LLM Processing */}
        <section id="section-ingest" className="workspace-section">
          <DocumentIngestPanel
            knownPeople={knownPeople}
            onOpenReviewQueue={() => handleSelectTab("review")}
          />
        </section>

        {/* Local AI Model Server Inspector (LM Studio & Strata) */}
        <section id="section-ai-status" className="workspace-section">
          <AiStatusPanel
            status={aiStatus}
            interactive
            onStatusUpdated={(st) => setAiStatus(st)}
          />
        </section>

        {/* Additional Custom Web Sources (User Request) */}
        <section id="section-sources" className="workspace-section">
          <CustomSourcesPanel />
        </section>

        {/* Dashboard & Evidence Coverage */}
        <section id="section-dashboard" className="workspace-section">
          <Dashboard />
        </section>

        {/* Research & GraphRAG Plan */}
        <section id="section-research" className="workspace-section">
          <Research />
        </section>

        {/* Open Web Archives Discovery */}
        <section id="section-discovery" className="workspace-section">
          <ArchiveDiscovery />
        </section>

        {/* Person Detail & Chronology Page */}
        <section id="section-person" className="workspace-section">
          <PersonPageView />
        </section>

        {/* Review Queue & Intake */}
        <section id="section-review" className="workspace-section">
          <ReviewQueue />
          <IdentityQueue />
        </section>
      </ErrorBoundary>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);

