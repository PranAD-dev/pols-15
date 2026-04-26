import { useEffect, useState, useMemo } from 'react';
import { useParams, useLocation, Link } from 'react-router-dom';
import { ArrowRight, MessageSquareHeart, Network, Map as MapIcon, Megaphone } from 'lucide-react';
import Nav from '@/components/Nav';
import KnowledgeGraph from '@/components/KnowledgeGraph';
import ClusterCard from '@/components/ClusterCard';
import type { SimulationState } from '@/lib/api';

type Tab = 'brief' | 'map' | 'graph' | 'voices';

export default function Results() {
  const { sessionId } = useParams();
  const loc = useLocation();
  const stateFromNav = (loc.state as SimulationState | null) ?? null;
  const [state, setState] = useState<SimulationState | null>(stateFromNav);
  const [tab, setTab] = useState<Tab>('brief');

  useEffect(() => {
    if (state || !sessionId) return;
    // If user reloaded the results page, fetch state from map-agent's data dump
    fetch(`/api/map/${sessionId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.statusText)))
      .then((d) => {
        // map-agent stores a frontend-shaped payload; reshape minimally
        setState({
          session_id: sessionId,
          policy_text: d?.parsed_policy?.summary ?? '',
          location: d?.place_scope ?? '',
          summary: d?.parsed_policy?.summary ?? '',
          entities: d?.knowledge_graph?.entities ?? [],
          relationships: d?.knowledge_graph?.relationships ?? [],
          affected_populations: [],
          selected_clusters: [],
          n_personas: 0,
          n_rounds: 0,
          news_post: '',
          rationale: '',
          cluster_reports: (d?.simulation_result?.agents ?? []).reduce(
            (acc: Record<string, any>, a: any) => {
              if (!acc[a.zone])
                acc[a.zone] = {
                  cluster_label: a.zone,
                  cluster_name: a.type,
                  final_sentiment: a.sentiment,
                  dominant_arguments: a.key_concerns ? a.key_concerns.split(', ') : [],
                  faction_split: { support: 0, oppose: 0, neutral: 0 },
                  sample_posts: [],
                  n_personas: 0,
                  n_rounds: 0,
                  sentiment_trajectory: [],
                };
              acc[a.zone].sample_posts.push({
                persona_id: String(a.id),
                persona_label: a.name,
                round: 0,
                sentiment: a.sentiment,
                text: a.quote,
              });
              return acc;
            },
            {}
          ),
          final_markdown: '',
          error: '',
          map_url: `/map/${sessionId}`,
        } as any);
      })
      .catch(() => {/* keep state null; UI shows empty */});
  }, [sessionId, state]);

  const sortedClusters = useMemo(() => {
    if (!state) return [];
    const list = Array.isArray(state.cluster_reports)
      ? state.cluster_reports
      : Object.values(state.cluster_reports as any);
    return [...list].sort((a: any, b: any) => a.final_sentiment - b.final_sentiment);
  }, [state]);

  if (!state) {
    return (
      <div className="min-h-screen pt-24 px-6 md:px-10">
        <Nav />
        <div className="max-w-3xl mx-auto text-muted">Loading session {sessionId}…</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen pt-24 pb-20 px-6 md:px-10">
      <Nav />

      <div className="max-w-7xl mx-auto">
        <div className="label">Simulation results</div>
        <h1 className="font-display font-bold text-3xl md:text-5xl tracking-tighter mt-3 max-w-4xl">
          {state.summary || state.policy_text.slice(0, 120)}
        </h1>
        <p className="mt-3 text-muted">{state.location}</p>

        {/* Tabs */}
        <div className="mt-10 flex flex-wrap gap-2 border-b border-edge">
          <TabBtn active={tab === 'brief'} onClick={() => setTab('brief')} icon={<MessageSquareHeart className="w-4 h-4" />}>
            Decision brief
          </TabBtn>
          <TabBtn active={tab === 'map'} onClick={() => setTab('map')} icon={<MapIcon className="w-4 h-4" />}>
            3D impact map
          </TabBtn>
          <TabBtn active={tab === 'graph'} onClick={() => setTab('graph')} icon={<Network className="w-4 h-4" />}>
            Stakeholder graph
          </TabBtn>
          <TabBtn active={tab === 'voices'} onClick={() => setTab('voices')} icon={<MessageSquareHeart className="w-4 h-4" />}>
            Cluster voices
          </TabBtn>
        </div>

        {/* Tab content */}
        <div className="mt-8 animate-fade-in">
          {tab === 'brief' && (
            <div className="grid lg:grid-cols-[1fr_320px] gap-8">
              <article className="card prose prose-invert max-w-none">
                {/* Render the report-agent's markdown verbatim */}
                <BriefMarkdown md={state.final_markdown} />
              </article>
              <aside className="space-y-4">
                <Link to={`/post/${state.session_id}`} state={state} className="card flex items-start gap-3 hover:border-accent/30 transition-all">
                  <div className="w-10 h-10 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
                    <Megaphone className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="font-display font-semibold">Post your position</div>
                    <p className="text-sm text-muted mt-1">Drafts ready for Twitter, Reddit, Facebook.</p>
                  </div>
                  <ArrowRight className="w-4 h-4 text-muted ml-auto self-center" />
                </Link>
                <Link to={`/dashboard/${state.session_id}`} state={state} className="card flex items-start gap-3 hover:border-accent/30 transition-all">
                  <div className="w-10 h-10 rounded-lg bg-accent2/10 border border-accent2/20 flex items-center justify-center text-accent2">
                    <Network className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="font-display font-semibold">Open dashboard</div>
                    <p className="text-sm text-muted mt-1">Live engagement on posted content.</p>
                  </div>
                  <ArrowRight className="w-4 h-4 text-muted ml-auto self-center" />
                </Link>
              </aside>
            </div>
          )}

          {tab === 'map' && state.session_id && (
            <div className="card p-0 overflow-hidden h-[82vh] bg-bg">
              <iframe
                src={`/map/${state.session_id}?embed=true`}
                title="3D Impact Map"
                className="w-full h-full border-0"
                allow="fullscreen"
              />
            </div>
          )}

          {tab === 'graph' && (
            <div className="card p-2 overflow-hidden h-[78vh]">
              <KnowledgeGraph entities={state.entities} relationships={state.relationships} />
            </div>
          )}

          {tab === 'voices' && (
            <div className="grid md:grid-cols-2 gap-4">
              {sortedClusters.map((c: any) => (
                <ClusterCard key={c.cluster_name} report={c} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function TabBtn({ active, onClick, icon, children }: { active: boolean; onClick: () => void; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={
        'inline-flex items-center gap-2 px-4 py-3 -mb-px border-b-2 text-sm transition-colors ' +
        (active ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink')
      }
    >
      {icon} {children}
    </button>
  );
}

function BriefMarkdown({ md }: { md: string }) {
  // Lightweight markdown renderer — good enough for the report-agent's output.
  // Avoids pulling in a full library; the report has a known shape (headers,
  // paragraphs, blockquotes, lists). Falls back to <pre> if nothing matches.
  if (!md.trim()) return <p className="text-muted">No brief available for this session.</p>;
  const html = md
    .replace(/^#### (.*)$/gm, '<h4>$1</h4>')
    .replace(/^### (.*)$/gm, '<h3>$1</h3>')
    .replace(/^## (.*)$/gm, '<h2>$1</h2>')
    .replace(/^# (.*)$/gm, '<h1>$1</h1>')
    .replace(/^> (.*)$/gm, '<blockquote>$1</blockquote>')
    .replace(/^- (.*)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/\n\n/g, '</p><p>');
  return <div className="prose-content" dangerouslySetInnerHTML={{ __html: `<p>${html}</p>` }} />;
}
