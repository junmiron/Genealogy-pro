/** The shape the API returns, written down once so the components cannot invent a field.

Mirrors `genealogy_pro/api/schemas.py`. The server is the authority; this file only describes what it
already sends, so a rename on either side shows up as a type error rather than an undefined cell.
*/

export type Proposal = {
  id: string;
  source_id: string;
  subject_person_id: string;
  claim_type: string;
  extracted_text: string;
  model_id: string;
  prompt_hash: string;
  status: "pending" | "accepted" | "rejected";
  value: string | null;
  event_date: string | null;
  media_id: string | null;
  transcript_segment_ids: string[];
  page_number: number | null;
  confidence: number | null;
  /** How an arrival row was matched to its person, and why; null for other proposals. */
  match_status: string | null;
  match_reason: string | null;
  decision_note: string | null;
  result_claim_id: string | null;
  created_at: string;
  decided_at: string | null;
};

export type IdentityCandidate = {
  id: string;
  person_a_id: string;
  person_b_id: string;
  provider_id: string;
  source_reference: string;
  score: number;
  band: string;
  signals: Record<string, number>;
  reason: string;
  status: "pending" | "confirmed" | "rejected";
  created_at: string;
};

export type IdentityQueueEntry = {
  candidate: IdentityCandidate;
  person_a: { id: string; label: string; normalized_name: string };
  person_b: { id: string; label: string; normalized_name: string };
};

export type IdentityDecision = {
  candidate_id: string;
  outcome: "confirmed" | "rejected";
  note: string;
  people_merged: false;
};

export type ArchiveProvider = {
  provider_id: string;
  display_name: string;
  search_fields: string[];
  supports_fetch: boolean;
  requires_credentials: boolean;
  provider_tier: string;
  terms_url: string;
  terms_checked_on: string;
  terms_notes: string;
};

export type ArchiveSearchHit = {
  provider_id: string;
  reference: string;
  person_name: string;
  role: string | null;
  event_type: string | null;
  event_date: string | null;
  event_place: string | null;
  source_type: string | null;
  url: string;
  archive: string;
};

export type ArchiveSearchResult = {
  provider_id: string;
  total_found: number;
  hits: ArchiveSearchHit[];
  fetched_at: string;
};

export type QueueEntry = {
  proposal: Proposal;
  person: { id: string; label: string; normalized_name: string };
  source: { id: string; citation: string; title: string; tier: string; record_date: string | null };
};

export type Decision = {
  proposal_id: string;
  outcome: "accepted" | "rejected";
  evidence_id: string | null;
  claim_id: string | null;
  note: string;
};

/** The tree, exactly as `app/routes/tree.py` sends it. A link's `evidence_count` is a witness
 * count — the number of extracts behind the line — and never a proof percentage. */
export type TreeNode = {
  person_id: string;
  label: string;
  generation: number;
  relation: string;
  birth_year: number | null;
  death_year: number | null;
  contested: boolean;
  caveat: string;
};

export type TreeLink = {
  child_id: string;
  parent_id: string;
  slot: string;
  band: string | null;
  score: number | null;
  evidence_count: number;
  claim_ids: string[];
  conflict_reasons: string[];
  dashed: boolean;
};

export type UnprovenLink = {
  child_id: string;
  child_label: string;
  parent_id: string;
  parent_label: string;
  band: string | null;
  score: number | null;
  reason_code: string;
  detail: string;
  evidence_count: number;
  claim_ids: string[];
};

export type Tree = {
  root_id: string;
  root_label: string;
  generations: number;
  band_floor: string;
  nodes: TreeNode[];
  links: TreeLink[];
  unproven: UnprovenLink[];
  truncated: boolean;
  omitted_nodes: number;
  discovered_nodes: number;
  retired_endpoints: string[];
};

export type TimelineEntry = {
  claim_id: string;
  event: string;
  as_written: string;
  anchor_year: number | null;
  value: string | null;
  status: string;
  band: string | null;
  score: number | null;
  evidence_count: number;
};

/** One conclusion's whole chain, as `/api/claims/{id}/chain` sends it (Task 1.14; SPEC §1 story 5).
 * `verdict` is the gate's answer recomputed from live evidence, not the stored status, and `gaps`
 * names the legs the chain does not have. Neither is a percentage. */
export type ChainWitness = {
  evidence_id: string;
  evidence_type: string;
  extracted_text: string;
  confidence: number | null;
  source_id: string;
  source_title: string;
  citation: string;
  tier: string;
  record_date: string | null;
  repository_reference: string | null;
  retrieved_at: string;
  provider_name: string;
  provider_kind: string;
  root_original_ids: string[];
  root_original_labels: string[];
  quality: number | null;
  analysis_note: string;
};

export type ChainSegment = {
  segment_id: string;
  text: string;
  confidence: number;
  model_id: string | null;
};

export type ChainMedia = {
  media_id: string;
  role: string;
  locator: string;
  mime_type: string;
  sha256: string | null;
  captured_at: string | null;
  segments: ChainSegment[];
  evidence_ids: string[];
};

export type ChainConflict = {
  contradiction_id: string;
  field_name: string;
  severity: string;
  explanation: string;
  sides: string[];
  resolved: boolean;
  outcome: string | null;
};

export type ChainComponent = {
  component: string;
  value: number;
  weight: number;
};

export type ChainStep = {
  at: string;
  actor: string;
  action: string;
  reason: string;
};

export type Chain = {
  claim_id: string;
  claim_type: string;
  subject_person_id: string;
  subject_label: string | null;
  status: string;
  band: string | null;
  score: number | null;
  policy_version: number | null;
  verdict: string;
  proven: boolean;
  failed_conditions: string[];
  witnesses: ChainWitness[];
  media: ChainMedia[];
  conflicts: ChainConflict[];
  calculation: ChainComponent[];
  trail: ChainStep[];
  gaps: string[];
  integrity: string[];
};

export type Timeline = {
  person_id: string;
  entries: TimelineEntry[];
  undated: TimelineEntry[];
  rejected: TimelineEntry[];
  witness_count: number;
};

/** A filed disagreement, as `app/routes/conflicts.py` sends it (Task 1.15; SPEC §14 acceptance 5).
 * `severity` is the word the comparison produced, never a number or a percentage. */
export type ConflictSide = {
  side: number;
  assertion: string;
  claim_id: string | null;
  evidence_id: string | null;
  owner: string;
  sources: string[];
};

export type Conflict = {
  id: string;
  subject_label: string;
  field_name: string;
  severity: string;
  explanation: string;
  sides: ConflictSide[];
  resolved: boolean;
  outcome: string | null;
  outcome_label: string | null;
  preferred_side: number | null;
};

/** Source coverage, as `/api/coverage` sends it (Task 1.17; SPEC §14 acceptance 1a). `headline` is
 * the server's own sentence — the panel prints it rather than rebuilding it — and `gaps` uses the
 * fixed vocabulary from the mapping doc: no_source, no_birth_date, no_death_record, no_place. */
export type CoverageGap = {
  person_id: string;
  label: string;
  gaps: string[];
  advice: string[];
};

export type AiModel = {
  model_id: string;
  loaded: boolean;
  context_length: number | null;
  vision: boolean;
  embeddings: boolean;
};

export type AiStatus = {
  backend: string;
  base_url: string;
  available: boolean;
  reason: string | null;
  guidance: string | null;
  note: string | null;
  models: AiModel[];
  off: string[];
  cached: boolean;
};

export type Coverage = {
  headline: string;
  total_people: number;
  people_with_any_source: number;
  people_with_authority_source: number;
  people_with_gaps: number;
  gaps: CoverageGap[];
};

export type SweepReport = {
  claims_swept: number;
  statements: number;
  conflicts_found: number;
  filed: number;
  already_on_file: number;
  notes: string[];
};

export type LivingStatus = {
  /** `living`, `not living` or `undecidable` — the server's own word, never a number. */
  status: string;
  /** Who made the call: `the record` or `the heuristic`. */
  source: string;
  reason: string;
};

/** One row in the live people directory (`GET /api/persons`). */
export type PersonDirectoryEntry = {
  id: string;
  label: string;
};

export type PersonPage = {
  person: {
    id: string;
    label: string;
    normalized_name: string;
    birth_year: number | null;
    death_year: number | null;
    sex: string | null;
  };
  living: LivingStatus;
  tree: Tree;
  timeline: Timeline;
  conflicts: Conflict[];
};

export class ApiError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });

  const body = await response.json();
  if (!response.ok) {
    // The server's message is already written for a person to read; repeating a generic
    // "request failed" would hide the reason the queue refused the decision.
    throw new ApiError(body?.message ?? body?.detail ?? `request to ${path} failed (${response.status})`);
  }
  return body;
}

export async function fetchQueue(person?: string): Promise<QueueEntry[]> {
  const query = person ? `?person=${encodeURIComponent(person)}` : "";
  return (await request(`/api/review/queue${query}`)) as QueueEntry[];
}

export async function acceptProposal(
  id: string,
  note: string,
  correction?: { value?: string; event_date?: string }
): Promise<Decision> {
  return (await request(`/api/review/${id}/accept`, {
    method: "POST",
    body: JSON.stringify({ note, ...correction }),
  })) as Decision;
}

export async function rejectProposal(id: string, note: string): Promise<Decision> {
  return (await request(`/api/review/${id}/reject`, {
    method: "POST",
    body: JSON.stringify({ note }),
  })) as Decision;
}

export async function fetchIdentityQueue(person?: string): Promise<IdentityQueueEntry[]> {
  const query = person ? `?person=${encodeURIComponent(person)}` : "";
  return (await request(`/api/identity/merge-candidates/queue${query}`)) as IdentityQueueEntry[];
}

export async function decideIdentityCandidate(
  id: string,
  outcome: "confirm" | "reject",
  note: string
): Promise<IdentityDecision> {
  return (await request(`/api/identity/merge-candidates/${encodeURIComponent(id)}/${outcome}`, {
    method: "POST",
    body: JSON.stringify({ note }),
  })) as IdentityDecision;
}

export async function fetchArchiveProviders(): Promise<ArchiveProvider[]> {
  return (await request("/api/archive/providers")) as ArchiveProvider[];
}

export async function searchArchive(
  provider: string,
  query: {
    name: string;
    birth_year?: number;
    event_place?: string;
    birth_place?: string;
    country_code?: string;
    record_type?: string;
    limit?: number;
  }
): Promise<ArchiveSearchResult> {
  return (await request(`/api/archive/${encodeURIComponent(provider)}/search`, {
    method: "POST",
    body: JSON.stringify(query),
  })) as ArchiveSearchResult;
}

/** The live people directory that powers the one shell person control and the tree focus selector.
 * It is a directory read, never the coverage report. */
export async function fetchPeopleDirectory(
  query = "",
  limit = 500
): Promise<PersonDirectoryEntry[]> {
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  params.set("limit", String(limit));
  return (await request(`/api/persons?${params.toString()}`)) as PersonDirectoryEntry[];
}

/** Read-only views. The browser never decides what a line means; the server's projection does, and
 * these calls only ask for a different *rendering* (depth, dashed gaps), never a different rule. */
export async function fetchTree(personId: string, generations = 5, includeUnproven = false): Promise<Tree> {
  const query = `?generations=${generations}&include_unproven=${includeUnproven}`;
  return (await request(`/api/tree/${encodeURIComponent(personId)}${query}`)) as Tree;
}

export async function fetchPersonPage(
  personId: string,
  generations = 5,
  includeUnproven = false
): Promise<PersonPage> {
  const query = `?generations=${generations}&include_unproven=${includeUnproven}`;
  return (await request(`/api/person/${encodeURIComponent(personId)}${query}`)) as PersonPage;
}

/** One conclusion's chain, read back from the server. The browser does not assemble a chain: every
 * leg in the response is a leg the server found in the database (ADR-018). */
export async function fetchChain(claimId: string): Promise<Chain> {
  return (await request(`/api/claims/${encodeURIComponent(claimId)}/chain`)) as Chain;
}

/** The sweep is a write, so it is a verb the researcher chooses (ADR-021) — the panel never runs it
 * on page load, because an unasked sweep that files rows is a side effect nobody authorised. */
/** The dashboard's headline number. Read-only: the panel asks for the report, it does not compute
 * one, and the counts come from live rows rather than a snapshot written at import time. */
export async function fetchCoverage(limit = 20): Promise<Coverage> {
  return (await request(`/api/coverage?limit=${limit}`)) as Coverage;
}

export async function scanConflicts(personId?: string): Promise<SweepReport> {
  const query = personId ? `?person=${encodeURIComponent(personId)}` : "";
  return (await request(`/api/conflicts/scan${query}`, { method: "POST" })) as SweepReport;
}

/** M4 retrieval (ADR-034). The package is the server's answer, not a list the browser assembles:
 * the engine decided what fits the token budget, what it left out, and whether it will answer at
 * all. `refusal_reason` is a normal result — an honest empty answer is different from a silent one
 * (SPEC §6 rule 1), so the view shows it in the researcher's language instead of an error stripe. */
export interface GraphragItem {
  id: string;
  kind: string;
  title: string | null;
  citation: string | null;
  text: string;
  score: number;
}

export interface GraphragPackage {
  question: string;
  results: GraphragItem[];
  token_count: number;
  token_budget: number;
  omitted_evidence: { count: number; reason: string | null };
  refusal_reason: string | null;
}

export interface RetrievalOptions {
  max_results?: number;
  token_budget?: number;
  use_embeddings?: boolean;
}

export async function queryGraphrag(
  question: string,
  options: RetrievalOptions = {}
): Promise<GraphragPackage> {
  return (await request("/api/graphrag/query", {
    method: "POST",
    body: JSON.stringify({ question, ...options }),
  })) as GraphragPackage;
}

/** The deterministic research plan (ADR-034). Same question, same database, same tasks — which is
 * what lets a plan be resumed and argued with. `observed_evidence` is what a retrieval for this
 * question actually returned, so `gap_report.missing` names the kinds the corpus still owes rather
 * than the kinds the plan happens to mention. */
export interface ResearchTaskRow {
  id: string;
  description: string;
  evidence_type: string | null;
  budget_hint: number;
  priority: number;
  status: string;
}

export interface ResearchPlan {
  question: string;
  tasks: ResearchTaskRow[];
  observed_evidence: string[];
  gap_report: { by_type: Record<string, number>; total: number; missing: string[] };
}

export async function planResearch(question: string): Promise<ResearchPlan> {
  return (await request("/api/research/plan", {
    method: "POST",
    body: JSON.stringify({ question }),
  })) as ResearchPlan;
}



/** The model server's own report, read from the server that probed it. The browser never

 * guesses whether a capability exists: it shows what the probe demonstrated and names what is off

 * (SPEC 14 acceptance 7 - an affordance must be visibly disabled, not silently missing). */

export async function fetchAiStatus(
  backend?: string,
  baseUrl?: string,
  refresh?: boolean
): Promise<AiStatus> {
  const params = new URLSearchParams();
  if (backend) params.append("backend", backend);
  if (baseUrl) params.append("base_url", baseUrl);
  if (refresh) params.append("refresh", "true");
  const query = params.toString() ? `?${params.toString()}` : "";
  return (await request(`/api/ai/status${query}`)) as AiStatus;
}

export type WorkspaceTree = {
  id: string;
  name: string;
  description: string;
  active_pack: string | null;
  person_count: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export async function fetchWorkspaceTrees(): Promise<WorkspaceTree[]> {
  return (await request("/api/workspace/trees")) as WorkspaceTree[];
}

export async function createWorkspaceTree(data: {
  id?: string;
  name: string;
  description?: string;
  active_pack?: string;
}): Promise<WorkspaceTree> {
  return (await request("/api/workspace/trees", {
    method: "POST",
    body: JSON.stringify(data),
  })) as WorkspaceTree;
}

export async function deleteWorkspaceTree(
  treeId: string
): Promise<{ status: string; deleted_tree_id: string; active_tree_id?: string }> {
  return (await request(`/api/workspace/trees/${encodeURIComponent(treeId)}`, {
    method: "DELETE",
  })) as { status: string; deleted_tree_id: string; active_tree_id?: string };
}

export async function activateWorkspaceTree(
  treeId: string
): Promise<{ status: string; active_tree_id: string; is_active: boolean }> {
  return (await request(`/api/workspace/trees/${encodeURIComponent(treeId)}/activate`, {
    method: "POST",
  })) as { status: string; active_tree_id: string; is_active: boolean };
}

export type ConsistencyFinding = {
  severity: "error" | "warning" | "info";
  code: string;
  person_id: string;
  person_name: string;
  message: string;
  relative_id: string | null;
  relative_name: string | null;
};

export type ConsistencyReport = {
  findings: ConsistencyFinding[];
  error_count: number;
  warning_count: number;
  info_count: number;
  total_count: number;
};

export async function fetchTreeConsistency(): Promise<ConsistencyReport> {
  return (await request("/api/tree/consistency")) as ConsistencyReport;
}

export type CreatedCanvasPerson = {
  id: string;
  given_name: string;
  surname: string;
  sex: string;
  birth_year: number | null;
  death_year: number | null;
  living: string;
};

export async function createPersonCanvas(data: {
  given_name: string;
  surname: string;
  sex?: string;
  birth_year?: number;
  death_year?: number;
  living?: string;
}): Promise<CreatedCanvasPerson> {
  return (await request("/api/tree/authoring/persons", {
    method: "POST",
    body: JSON.stringify(data),
  })) as CreatedCanvasPerson;
}

export async function linkParentChildCanvas(data: {
  child_id: string;
  parent_id: string;
}): Promise<{ claim_id: string; child_id: string; parent_id: string; role: string; claim_type: string }> {
  return (await request("/api/tree/authoring/parent-child", {
    method: "POST",
    body: JSON.stringify(data),
  })) as { claim_id: string; child_id: string; parent_id: string; role: string; claim_type: string };
}

export async function linkSpouseCanvas(data: {
  person_a_id: string;
  person_b_id: string;
  marriage_year?: number;
}): Promise<{ claim_id: string; person_a_id: string; person_b_id: string; claim_type: string }> {
  return (await request("/api/tree/authoring/spouses", {
    method: "POST",
    body: JSON.stringify(data),
  })) as { claim_id: string; person_a_id: string; person_b_id: string; claim_type: string };
}

export type PersonRelationship = {
  claim_id: string;
  claim_type: string;
  role: string;
  label: string;
  person_id: string;
  name: string;
  sex: string | null;
  birth_year: number | null;
  death_year: number | null;
  lifespan: string | null;
  event_date: string | null;
};

export async function updatePersonCanvas(
  personId: string,
  data: {
    given_name?: string;
    surname?: string;
    sex?: string;
    birth_year?: number | null;
    death_year?: number | null;
    living?: string;
  }
): Promise<CreatedCanvasPerson> {
  return (await request(`/api/tree/authoring/persons/${encodeURIComponent(personId)}`, {
    method: "PUT",
    body: JSON.stringify(data),
  })) as CreatedCanvasPerson;
}

export async function fetchPersonRelationships(personId: string): Promise<PersonRelationship[]> {
  return (await request(
    `/api/tree/authoring/persons/${encodeURIComponent(personId)}/relationships`
  )) as PersonRelationship[];
}

export async function removeRelationship(
  claimId: string,
  personAId?: string,
  personBId?: string
): Promise<{ status: string; removed_claim_id: string }> {
  const params = new URLSearchParams();
  if (personAId) params.set("person_a_id", personAId);
  if (personBId) params.set("person_b_id", personBId);
  const q = params.toString() ? `?${params.toString()}` : "";
  return (await request(`/api/tree/authoring/relationships/${encodeURIComponent(claimId)}${q}`, {
    method: "DELETE",
  })) as { status: string; removed_claim_id: string };
}

export async function deletePersonCanvas(
  personId: string
): Promise<{ status: string; deleted_person_id: string }> {
  return (await request(`/api/tree/authoring/persons/${encodeURIComponent(personId)}`, {
    method: "DELETE",
  })) as { status: string; deleted_person_id: string };
}

export async function addPersonMilestone(data: {
  person_id: string;
  event_type: string;
  event_date?: string;
  value?: string;
}): Promise<{ claim_id: string; claim_type: string; status: string; subject_person_id: string; value: string | null }> {
  return (await request("/api/tree/authoring/milestones", {
    method: "POST",
    body: JSON.stringify(data),
  })) as { claim_id: string; claim_type: string; status: string; subject_person_id: string; value: string | null };
}

export type CustomSource = {
  id: string;
  name: string;
  base_url: string;
  search_url_template: string;
  country: string;
  record_types: string[];
  tier: number;
  description: string;
  created_at: string;
};

export async function fetchCustomSources(): Promise<CustomSource[]> {
  return (await request("/api/sources/custom")) as CustomSource[];
}

export async function createCustomSource(data: {
  name: string;
  base_url: string;
  search_url_template: string;
  country?: string;
  record_types?: string[];
  tier?: number;
  description?: string;
}): Promise<CustomSource> {
  return (await request("/api/sources/custom", {
    method: "POST",
    body: JSON.stringify(data),
  })) as CustomSource;
}

export async function deleteCustomSource(id: string): Promise<{ status: string; id: string }> {
  return (await request(`/api/sources/custom/${encodeURIComponent(id)}`, {
    method: "DELETE",
  })) as { status: string; id: string };
}

/* Phase 2: Open Register Packs and Deep Research Agent */

export type OpenRegisterSource = {
  id: string;
  name: string;
  country: string;
  category: string;
  base_url: string;
  search_url_template: string;
  description: string;
  tier: number;
  record_types: string[];
  is_custom: boolean;
  search_url?: string | null;
  /** Derived from the source's access profile: how it may be searched, and why. */
  access_method?: string;
  access_reason?: string;
};

export async function fetchPacksSources(
  country?: string,
  category?: string
): Promise<OpenRegisterSource[]> {
  const params = new URLSearchParams();
  if (country) params.set("country", country);
  if (category) params.set("category", category);
  const q = params.toString() ? `?${params.toString()}` : "";
  return (await request(`/api/research/packs/sources${q}`)) as OpenRegisterSource[];
}

export async function searchOpenRegisters(query: {
  surname: string;
  given_name: string;
  country?: string;
  category?: string;
  year?: number;
}): Promise<OpenRegisterSource[]> {
  return (await request("/api/research/search-open-registers", {
    method: "POST",
    body: JSON.stringify(query),
  })) as OpenRegisterSource[];
}

export type ResearchLead = {
  source_id: string;
  source_name: string;
  country: string;
  category: string;
  lead_description: string;
  search_url: string;
  tier: number;
  priority: number;
  /** Derived from the source's access profile: how it may be searched, and why. */
  access_method?: string;
  access_reason?: string;
};

export type DeepResearchDossier = {
  person_id: string;
  person_name: string;
  birth_year: number | null;
  death_year: number | null;
  identified_gaps: string[];
  leads: ResearchLead[];
  local_findings: string[];
  recommended_strategy: string;
  backend_used?: string | null;
  model_used?: string | null;
};

export async function investigatePerson(
  personId: string,
  country?: string,
  aiBackend?: string,
  aiBaseUrl?: string,
  modelId?: string
): Promise<DeepResearchDossier> {
  const params = new URLSearchParams();
  if (country) params.append("country", country);
  if (aiBackend) params.append("ai_backend", aiBackend);
  if (aiBaseUrl) params.append("ai_base_url", aiBaseUrl);
  if (modelId) params.append("model_id", modelId);
  const q = params.toString() ? `?${params.toString()}` : "";
  return (await request(`/api/research/investigate/${encodeURIComponent(personId)}${q}`, {
    method: "POST",
  })) as DeepResearchDossier;
}

export type ResearchRun = {
  id: string;
  note: string;
  created_at: string;
};

export type ResearchItemState =
  | "pending"
  | "needs_confirmation"
  | "waiting_user"
  | "running"
  | "done"
  | "skipped";

export type ResearchItem = {
  id: string;
  run_id: string;
  search_key: string;
  source_id: string;
  surnames: string[];
  year_from: number | null;
  year_to: number | null;
  person_ids: string[];
  state: ResearchItemState;
  state_reason: string;
  created_at: string;
  updated_at: string;
};

export type ResearchRunCreated = {
  run: ResearchRun;
  items: ResearchItem[];
};

export type PastedResearchResults = {
  item_id: string;
  outcome: string;
  state: ResearchItemState;
  /** Every candidate row the page held, matched or not. */
  rows: string[];
  reasons: string[];
  warning: string | null;
  proposal_ids: string[];
};

export async function createResearchRun(
  personIds: string[],
  options: { note?: string; force?: boolean; reference_year?: number } = {}
): Promise<ResearchRunCreated> {
  return (await request("/api/research/runs", {
    method: "POST",
    body: JSON.stringify({ person_ids: personIds, ...options }),
  })) as ResearchRunCreated;
}

export async function fetchResearchItems(
  runId: string,
  options: { state?: ResearchItemState; limit?: number; offset?: number } = {}
): Promise<ResearchItem[]> {
  const params = new URLSearchParams();
  if (options.state) params.set("state", options.state);
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  if (options.offset !== undefined) params.set("offset", String(options.offset));
  const query = params.toString() ? `?${params.toString()}` : "";
  return (await request(
    `/api/research/runs/${encodeURIComponent(runId)}/items${query}`
  )) as ResearchItem[];
}

export async function confirmResearchItem(itemId: string): Promise<ResearchItem> {
  return (await request(`/api/research/items/${encodeURIComponent(itemId)}/confirm`, {
    method: "POST",
  })) as ResearchItem;
}

export async function pasteResearchItem(
  itemId: string,
  text: string,
  options: { document_type?: string; ai_backend?: string; model_id?: string } = {}
): Promise<PastedResearchResults> {
  return (await request(`/api/research/items/${encodeURIComponent(itemId)}/paste`, {
    method: "POST",
    body: JSON.stringify({ text, ...options }),
  })) as PastedResearchResults;
}

export type AssistedChallenge = {
  kind: string;
  image: string | null;
  note: string;
};

export type AssistedRun = {
  item_id: string;
  kind: string;
  message: string;
  session_id: string | null;
  challenge: AssistedChallenge | null;
  pasted: PastedResearchResults | null;
  state: ResearchItemState | null;
};

export async function startAssistedSearch(
  itemId: string,
  headless = true
): Promise<AssistedRun> {
  const query = headless ? "" : "?headless=false";
  return (await request(
    `/api/research/items/${encodeURIComponent(itemId)}/assisted${query}`,
    { method: "POST" }
  )) as AssistedRun;
}

export async function answerAssistedSearch(
  itemId: string,
  sessionId: string,
  answer: string
): Promise<AssistedRun> {
  return (await request(
    `/api/research/items/${encodeURIComponent(itemId)}/assisted/${encodeURIComponent(
      sessionId
    )}/answer`,
    { method: "POST", body: JSON.stringify({ answer }) }
  )) as AssistedRun;
}

export type DocumentIntakeResult = {
  media_id: string;
  source_id: string;
  file_path: string;
  document_type: string;
  transcription: string;
  segments_count: number;
  proposals_created: number;
  proposal_ids: string[];
  ai_backend?: string | null;
  model_id?: string | null;
  /** Arrival records only: passenger lines read, reasons for lines not queued, page warning. */
  arrival_rows?: string[];
  arrival_reasons?: string[];
  arrival_warning?: string | null;
};

export type DocumentIntakePayload = {
  file_path?: string;
  file_content_base64?: string;
  file_name?: string;
  document_type: string;
  subject_person_id?: string;
  title?: string;
  raw_text?: string;
  ai_backend?: string;
  ai_base_url?: string;
  model_id?: string;
};

export async function ingestDocument(data: DocumentIntakePayload): Promise<DocumentIntakeResult> {
  return (await request("/api/intake/document", {
    method: "POST",
    body: JSON.stringify(data),
  })) as DocumentIntakeResult;
}

export type BulkImportResult = {
  run_id: string;
  mode: string;
  folder_path: string;
  files_discovered: number;
  files_processed: number;
  proposals_created: number;
  unmatched: number;
  duplicates_skipped: number;
  failed: number;
  details: { file?: string; status?: string; proposals?: number; reason?: string; error?: string; person_id?: string; proposal_id?: string }[];
};

export type BulkImportPayload = {
  folder_path: string;
  mode: "selected_person" | "match_existing";
  subject_person_id?: string;
  ai_backend?: string;
  ai_base_url?: string;
  model_id?: string;
};

export async function bulkImportDocuments(data: BulkImportPayload): Promise<BulkImportResult> {
  return (await request("/api/intake/bulk-import", {
    method: "POST",
    body: JSON.stringify(data),
  })) as BulkImportResult;
}

export type MapEventItem = {
  claim_id: string;
  person_id: string;
  person_name: string;
  event_type: string;
  date_str: string | null;
  anchor_year: number | null;
  raw_place: string;
};

export type MapPlaceNode = {
  id: string;
  label: string;
  country_code: string;
  latitude: number;
  longitude: number;
  event_count: number;
  events: MapEventItem[];
};

export type MigrationStep = {
  from_place: string;
  from_lat: number;
  from_lng: number;
  to_place: string;
  to_lat: number;
  to_lng: number;
  year: number | null;
  event_type: string;
};

export type PersonTrajectory = {
  person_id: string;
  person_name: string;
  steps: MigrationStep[];
  total_distance_km: number;
};

export type MigrationCorridor = {
  id: string;
  origin_name: string;
  origin_country: string;
  origin_lat: number;
  origin_lng: number;
  dest_name: string;
  dest_country: string;
  dest_lat: number;
  dest_lng: number;
  person_count: number;
  people_summary: { person_id: string; person_name: string; year: number | null }[];
};

export type WorldMapData = {
  places: MapPlaceNode[];
  corridors: MigrationCorridor[];
  trajectories: PersonTrajectory[];
  summary: {
    total_mapped_people: number;
    total_mapped_places: number;
    total_corridors: number;
    countries: string[];
    min_year: number | null;
    max_year: number | null;
  };
};

export async function fetchWorldMapData(options?: {
  personId?: string;
  minYear?: number;
  maxYear?: number;
}): Promise<WorldMapData> {
  const params = new URLSearchParams();
  if (options?.personId) params.append("person_id", options.personId);
  if (options?.minYear !== undefined) params.append("min_year", options.minYear.toString());
  if (options?.maxYear !== undefined) params.append("max_year", options.maxYear.toString());
  const query = params.toString() ? `?${params.toString()}` : "";
  return (await request(`/api/map/world-data${query}`)) as WorldMapData;
}

export type GedcomFinding = {
  code: string;
  severity: string;
  message: string;
  line_no?: number | null;
  detail?: string;
};

export type GedcomGap = {
  record_id?: string | null;
  line_no?: number | null;
  name?: string | null;
  gaps: string[];
  advice: string[];
};

export type GedcomOperationResponse = {
  success: boolean;
  file_name: string;
  aborted: boolean;
  dry_run: boolean;
  total_persons: number;
  total_families: number;
  total_sources: number;
  created_counts: Record<string, number>;
  updated_counts: Record<string, number>;
  reused_counts: Record<string, number>;
  findings: GedcomFinding[];
  error_count: number;
  warning_count: number;
  gaps: GedcomGap[];
};

export async function inspectGedcom(payload: {
  file_path?: string;
  gedcom_content?: string;
}): Promise<GedcomOperationResponse> {
  return (await request("/api/gedcom/inspect", {
    method: "POST",
    body: JSON.stringify(payload),
  })) as GedcomOperationResponse;
}

export type SetupGpu = {
  name: string;
  vendor: string;
  dedicated_vram_bytes: number;
  free_vram_bytes: number | null;
  driver_version: string | null;
  cuda_major: number | null;
  source: string;
};

export type SetupHardware = {
  gpus: SetupGpu[];
  ram_bytes: number;
  usable_vram_bytes: number;
  usable_gpu: SetupGpu | null;
  note: string | null;
};

export type SetupModelFile = {
  name: string;
  role: string;
  size_bytes: number;
};

export type SetupModel = {
  id: string;
  family: "qwen" | "gemma" | string;
  display_name: string;
  repo: string;
  revision: string;
  license: string;
  license_url: string;
  context: number;
  total_bytes: number;
  files: SetupModelFile[];
  rank: number;
  cpu_opt_in: boolean;
  required_vram_bytes: number;
  fits: boolean;
};

export type SetupRecommendation = {
  default: string | null;
  alternatives: string[];
  cpu_opt_in: string | null;
  context: number;
  cpu_opt_in_context: number;
  reason: string | null;
};

export type SetupRuntimeState =
  | "not_installed"
  | "runtime_missing"
  | "downloading"
  | "starting"
  | "ready"
  | "stopped"
  | "failed";

export type SetupRuntime = {
  state: SetupRuntimeState | string;
  backend: string | null;
  model_id: string | null;
  context: number | null;
  port: number | null;
  download_entry: string | null;
  bytes_received: number;
  total_bytes: number;
  reason: string | null;
  guidance: string | null;
};

export type SetupChoice = "local" | "cloud" | "skip";

export type SetupStatus = {
  setup_choice: SetupChoice | null;
  needs_setup: boolean;
  library_dir: string;
  settings: {
    schema: number;
    setup_choice: SetupChoice | null;
    library_dir: string;
    cloud: { base_url: string; model: string; has_key: boolean };
    local: { model_id: string | null; context: number | null };
  };
  cloud: { base_url: string; model: string; has_key: boolean };
  local: { model_id: string | null; context: number | null };
  runtime: SetupRuntime;
  hardware: SetupHardware;
  models: SetupModel[];
  recommendation: SetupRecommendation;
};

export type SetupCloudResult = {
  saved: boolean;
  setup_choice: "cloud";
  base_url: string;
  model: string;
  has_key: boolean;
  available: boolean;
  reason: string | null;
  guidance: string | null;
  models: string[];
};

export async function fetchSetupStatus(refresh = false): Promise<SetupStatus> {
  const query = refresh ? "?refresh=true" : "";
  return (await request(`/api/setup/status${query}`)) as SetupStatus;
}

export async function saveSetupChoice(choice: SetupChoice): Promise<SetupStatus> {
  return (await request("/api/setup/choice", {
    method: "PUT",
    body: JSON.stringify({ choice }),
  })) as SetupStatus;
}

export async function saveCloudSetup(payload: {
  base_url: string;
  model: string;
  api_key: string;
}): Promise<SetupCloudResult> {
  return (await request("/api/setup/cloud", {
    method: "PUT",
    body: JSON.stringify(payload),
  })) as SetupCloudResult;
}

export async function fetchSetupModels(
  refresh = false
): Promise<Pick<SetupStatus, "hardware" | "models" | "recommendation">> {
  const query = refresh ? "?refresh=true" : "";
  return (await request(`/api/setup/models${query}`)) as Pick<
    SetupStatus,
    "hardware" | "models" | "recommendation"
  >;
}

export async function startModelDownload(
  entryId: string,
  licenseConfirmed: boolean
): Promise<{ started: boolean; runtime: SetupRuntime }> {
  return (await request("/api/setup/download", {
    method: "POST",
    body: JSON.stringify({ entry_id: entryId, license_confirmed: licenseConfirmed }),
  })) as { started: boolean; runtime: SetupRuntime };
}

export async function cancelModelDownload(): Promise<{
  cancelled: boolean;
  runtime: SetupRuntime;
}> {
  return (await request("/api/setup/download", { method: "DELETE" })) as {
    cancelled: boolean;
    runtime: SetupRuntime;
  };
}


export async function importGedcom(payload: {
  file_path?: string;
  gedcom_content?: string;
  file_name?: string;
  dry_run?: boolean;
}): Promise<GedcomOperationResponse> {
  return (await request("/api/gedcom/import", {
    method: "POST",
    body: JSON.stringify(payload),
  })) as GedcomOperationResponse;
}




