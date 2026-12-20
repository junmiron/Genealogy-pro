/** The shell's content: one route, one mounted section, one boundary per destination.
 *
 * Lazy imports keep every destination out of the initial bundle. The router renders only what
 * the route names, so a panel's mount effects run only when its section is actually shown.
 */

import { lazy, Suspense, useEffect, useState } from "react";

import { Chain, fetchChain, AiStatus } from "../lib/api";
import type { PersonRef, Route } from "../lib/workspace-store";
import type { PersonDirectoryEntry } from "../lib/api";
import { useLocale, type MessageKey } from "../lib/i18n";
import { ChainPanel } from "../components/chain-panel";
import { ErrorBanner } from "../components/error-banner";
import { ErrorBoundary } from "../components/error-boundary";

const TreeStudio = lazy(() =>
  import("./tree-studio").then((m) => ({ default: m.TreeStudio }))
);
const LifeStoryTimeline = lazy(() =>
  import("../components/life-story-timeline").then((m) => ({ default: m.LifeStoryTimeline }))
);
const WorldMapStudio = lazy(() =>
  import("../components/world-map-studio").then((m) => ({ default: m.WorldMapStudio }))
);
const ConsistencyPanel = lazy(() =>
  import("../components/consistency-panel").then((m) => ({ default: m.ConsistencyPanel }))
);
const DeepResearchPanel = lazy(() =>
  import("../components/deep-research-panel").then((m) => ({ default: m.DeepResearchPanel }))
);
const DocumentIngestPanel = lazy(() =>
  import("../components/document-ingest-panel").then((m) => ({ default: m.DocumentIngestPanel }))
);
const CustomSourcesPanel = lazy(() =>
  import("../components/custom-sources-panel").then((m) => ({ default: m.CustomSourcesPanel }))
);
const AiStatusPanel = lazy(() =>
  import("../components/ai-status").then((m) => ({ default: m.AiStatusPanel }))
);
const Dashboard = lazy(() => import("./dashboard").then((m) => ({ default: m.Dashboard })));
const Research = lazy(() => import("./research").then((m) => ({ default: m.Research })));
const ArchiveDiscovery = lazy(() =>
  import("./archive-discovery").then((m) => ({ default: m.ArchiveDiscovery }))
);
const PersonPageView = lazy(() =>
  import("./person-page").then((m) => ({ default: m.PersonPageView }))
);
const ReviewQueue = lazy(() =>
  import("./review-queue").then((m) => ({ default: m.ReviewQueue }))
);
const IdentityQueue = lazy(() =>
  import("./identity-queue").then((m) => ({ default: m.IdentityQueue }))
);

interface DestinationRouterProps {
  route: Route;
  person: PersonRef | null;
  aiStatus: AiStatus | null;
  people?: PersonDirectoryEntry[];
  onOpenPersonPage: (personId: string) => void;
  onOpenChain: (claimId: string) => void;
  onRefreshWorkspace: () => void;
  onSelectSection: (section: string) => void;
  onAiStatusUpdated: (status: AiStatus) => void;
}

/** One claim: read its chain and render it. The claim id never becomes a person search. */
function ClaimRoute({ claimId }: { claimId: string }) {
  const { t } = useLocale();
  const [chain, setChain] = useState<Chain | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setChain(null);
    setError("");
    fetchChain(claimId)
      .then((next) => {
        if (!cancelled) setChain(next);
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : t("router.chainError"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [claimId]);

  if (error !== "") return <ErrorBanner message={error} />;
  if (chain === null) return <p>{t("router.readingChain")}</p>;
  return <ChainPanel chain={chain} />;
}

function SectionView(
  props: DestinationRouterProps,
  section: string,
  t: (key: MessageKey) => string
) {
  const {
    person,
    aiStatus,
    people,
    onOpenPersonPage,
    onOpenChain,
    onRefreshWorkspace,
    onSelectSection,
    onAiStatusUpdated,
  } = props;
  const personLabel = person?.label ?? "";
  switch (section) {
    case "tree":
      return (
        <TreeStudio
          onOpenPersonPage={onOpenPersonPage}
          onOpenChain={onOpenChain}
          onRefreshWorkspace={onRefreshWorkspace}
          onOpenSection={onSelectSection}
          people={people}
          person={person}
        />
      );
    case "timeline":
      return (
        <LifeStoryTimeline
          personId={person?.id ?? ""}
          personLabel={personLabel}
          onOpenPersonPage={onOpenPersonPage}
          onOpenTree={() => onSelectSection("tree")}
        />
      );
    case "world-map":
      return (
        <WorldMapStudio
          personId={person?.id ?? ""}
          personLabel={personLabel}
          onOpenPersonPage={onOpenPersonPage}
          onOpenTimeline={(personId) => {
            onOpenPersonPage(personId);
            onSelectSection("timeline");
          }}
        />
      );
    case "coherence":
      return <ConsistencyPanel onSelectPerson={onOpenPersonPage} />;
    case "deep-research":
      return <DeepResearchPanel personId={person?.id ?? ""} personLabel={personLabel} />;
    case "ingest":
      return (
        <DocumentIngestPanel
          personId={person?.id ?? ""}
          personLabel={personLabel}
          onOpenReviewQueue={() => onSelectSection("review")}
        />
      );
    case "ai-status":
      return (
        <AiStatusPanel
          status={aiStatus}
          interactive
          onStatusUpdated={onAiStatusUpdated}
        />
      );
    case "sources":
      return <CustomSourcesPanel />;
    case "dashboard":
      return (
        <Dashboard
          person={person}
          onSelectSection={onSelectSection}
          onOpenPersonPage={onOpenPersonPage}
        />
      );
    case "research":
      return <Research />;
    case "discovery":
      return <ArchiveDiscovery />;
    case "review":
      return (
        <>
          <ReviewQueue />
          <IdentityQueue />
        </>
      );
    default:
      return <p>{t("router.unknownSection")}</p>;
  }
}

export function DestinationRouter(props: DestinationRouterProps) {
  const { route } = props;
  const { t } = useLocale();

  return (
    <ErrorBoundary
      key={route.kind === "section" ? route.destination : route.kind}
      fallbackTitle={t("router.boundaryTitle")}
    >
      <Suspense fallback={<p className="workspace-loading">{t("router.loading")}</p>}>
        {route.kind === "person" ? (
          <PersonPageView personId={route.personId} />
        ) : route.kind === "claim" ? (
          <ClaimRoute claimId={route.claimId} />
        ) : (
          SectionView(props, route.section, t)
        )}
      </Suspense>
    </ErrorBoundary>
  );
}
