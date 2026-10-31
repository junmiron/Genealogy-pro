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

export type Timeline = {
  person_id: string;
  entries: TimelineEntry[];
  undated: TimelineEntry[];
  rejected: TimelineEntry[];
  witness_count: number;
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
  tree: Tree;
  timeline: Timeline;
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
