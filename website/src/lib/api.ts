// Thin client over the orchestrator's HTTP API + map-agent + social-media draft sidecar.
// Vite dev-server proxies these paths (see vite.config.ts):
//   /api/orchestrator/*  →  http://127.0.0.1:8000
//   /api/map/*           →  http://127.0.0.1:8888
//   /api/social/*        →  http://127.0.0.1:8007

export interface Entity {
  name: string;
  type: string;
  description: string;
}
export interface Relationship {
  source: string;
  target: string;
  relation: string;
}
export interface AffectedPopulation {
  label: string;
  magnitude: number;
  reason: string;
}
export interface PersonaPost {
  persona_id: string;
  persona_label: string;
  round: number;
  sentiment: number;
  text: string;
}
export interface ClusterReport {
  cluster_name: string;
  cluster_label: string;
  n_personas: number;
  n_rounds: number;
  sentiment_trajectory: number[];
  final_sentiment: number;
  dominant_arguments: string[];
  faction_split: Record<string, number>;
  sample_posts: PersonaPost[];
}
export interface SimulationState {
  session_id: string;
  policy_text: string;
  location: string;
  summary: string;
  entities: Entity[];
  relationships: Relationship[];
  affected_populations: AffectedPopulation[];
  selected_clusters: string[];
  n_personas: number;
  n_rounds: number;
  news_post: string;
  rationale: string;
  cluster_reports: ClusterReport[];
  final_markdown: string;
  error: string;
  map_url?: string;
}

export interface RunRequest {
  policy_text: string;
  location?: string;
  user_address?: string;
}

export async function runSimulation(req: RunRequest): Promise<SimulationState> {
  const resp = await fetch('/api/orchestrator/api/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  if (!resp.ok) throw new Error(`run failed: ${resp.status} ${await resp.text()}`);
  return resp.json();
}

export async function getMapData(sessionId: string): Promise<unknown> {
  const resp = await fetch(`/api/map/${sessionId}`);
  if (!resp.ok) throw new Error(`map data ${sessionId}: ${resp.status}`);
  return resp.json();
}

export const mapEmbedUrl = (sessionId: string) => `/map/${sessionId}`;
