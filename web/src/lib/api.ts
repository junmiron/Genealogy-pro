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
  decision_note: string | null;
  result_claim_id: string | null;
  created_at: string;
  decided_at: string | null;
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
    throw new ApiError(body?.message ?? `request to ${path} failed (${response.status})`);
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



/** The model server's own report, read from the server that probed it. The browser never

 * guesses whether a capability exists: it shows what the probe demonstrated and names what is off

 * (SPEC 14 acceptance 7 - an affordance must be visibly disabled, not silently missing). */

export async function fetchAiStatus(backend?: string): Promise<AiStatus> {

  const query = backend ? `?backend=${encodeURIComponent(backend)}` : "";

  return (await request(`/api/ai/status${query}`)) as AiStatus;

}

