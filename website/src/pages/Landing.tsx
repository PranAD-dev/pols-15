import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Globe2,
  Network,
  MessageSquareHeart,
  BarChart3,
  Megaphone,
  Wrench,
  GitBranch,
  Users,
} from 'lucide-react';
import Nav from '@/components/Nav';

export default function Landing() {
  return (
    <div className="min-h-screen pt-20">
      <Nav />

      {/* HERO */}
      <section className="relative px-6 md:px-10 pt-24 pb-32">
        <div className="max-w-6xl mx-auto">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full glass text-xs text-muted mb-8 animate-fade-in">
            <span className="w-1.5 h-1.5 rounded-full bg-accent2 animate-pulse" />
            For school board, city council, state house, and Congress
          </div>
          <h1 className="font-display font-bold text-5xl md:text-7xl tracking-tighter leading-[1.05] max-w-4xl">
            Running for office?<br />
            <span className="text-accent">We get you.</span>
          </h1>
          <p className="mt-8 text-xl md:text-2xl text-muted max-w-3xl leading-relaxed">
            The complete campaign toolbox. Pressure-test your policy against simulated voters, talk to constituents in character, draft and post your position, then watch real reactions roll in. Big-budget tools for first-time candidates.
          </p>
          <div className="mt-10 flex flex-wrap gap-4">
            <Link to="/run" className="btn-primary text-base px-7 py-4">
              <Wrench className="w-4 h-4" />
              Open the toolbox
              <ArrowRight className="w-4 h-4" />
            </Link>
            <a href="#tools" className="btn-outline text-base px-7 py-4">
              See what's inside
            </a>
          </div>

          <div className="mt-20 grid grid-cols-2 md:grid-cols-4 gap-6 text-sm">
            <Stat label="tools in the box" value="6" />
            <Stat label="agents in pipeline" value="11" />
            <Stat label="demographic clusters" value="7" />
            <Stat label="time per simulation" value="~90s" />
          </div>
        </div>
      </section>

      {/* THE TOOLBOX */}
      <section id="tools" className="px-6 md:px-10 py-24 border-t border-edge">
        <div className="max-w-6xl mx-auto">
          <div className="label mb-3">The toolbox</div>
          <h2 className="font-display font-bold text-3xl md:text-5xl tracking-tight max-w-3xl">
            Six campaign tools.<br />One workspace.
          </h2>
          <p className="mt-6 text-lg text-muted max-w-3xl">
            Each tool plugs into the next. Drop a policy in once and the entire workshop spins up around it — graph, simulation, conversations, drafts, posts, dashboard.
          </p>

          <div className="mt-16 grid md:grid-cols-3 gap-5">
            <Tool
              n={1}
              tag="SIMULATE"
              icon={<Globe2 className="w-5 h-5" />}
              title="Public-reaction simulator"
              body="Run your policy against 7 demographic clusters. See sentiment, faction split, and dominant arguments per group before announcing."
            />
            <Tool
              n={2}
              tag="MAP"
              icon={<Globe2 className="w-5 h-5" />}
              title="3D impact globe"
              body="Each cluster lights up on a Mapbox 3D globe centered on your policy's city. Click any zone to read the actual sample posts our simulated voters wrote."
            />
            <Tool
              n={3}
              tag="STAKEHOLDERS"
              icon={<Network className="w-5 h-5" />}
              title="Knowledge graph"
              body="Auto-extracted force-directed graph of who pushes for the policy, who's squeezed, who has to enforce it — with their relationships typed and labeled."
            />
            <Tool
              n={4}
              tag="LISTENING"
              icon={<MessageSquareHeart className="w-5 h-5" />}
              title="Talk to a constituent"
              body="Every cluster has a chat agent. After the sim, drill in: 'Maria, 34, gig worker — what would flip you?' She answers in character with real life details."
            />
            <Tool
              n={5}
              tag="OUTREACH"
              icon={<Megaphone className="w-5 h-5" />}
              title="Posting & advocacy"
              body="Pre-drafted tweet, Reddit post, and Facebook post tailored to your position. $1 via Stripe per platform — we post on your authorized accounts."
            />
            <Tool
              n={6}
              tag="MEASURE"
              icon={<BarChart3 className="w-5 h-5" />}
              title="Live engagement dashboard"
              body="Real engagement on your posts — likes, replies, sentiment per cluster. Compare your simulated reactions against what voters actually said."
            />
          </div>
        </div>
      </section>

      {/* WHO IT'S FOR */}
      <section id="features" className="px-6 md:px-10 py-24 border-t border-edge">
        <div className="max-w-6xl mx-auto">
          <div className="label mb-3">Who this is for</div>
          <h2 className="font-display font-bold text-3xl md:text-5xl tracking-tight max-w-3xl">
            Big-budget tools for first-time candidates.
          </h2>
          <p className="mt-6 text-lg text-muted max-w-3xl">
            Senate campaigns spend $50k+ per polling cycle. Local races can't. We do for $1 what an agency does for $10,000 — synthetic voter testing, real-world A/B feedback, all in 90 seconds.
          </p>

          <div className="mt-16 grid md:grid-cols-4 gap-4">
            {[
              { tier: 'School board', use: 'Test parent vs. teacher reactions to curriculum changes' },
              { tier: 'City council', use: 'Pressure-test zoning, transit, business licensing proposals' },
              { tier: 'State house', use: 'Run wage, housing, healthcare policy past constituency simulations' },
              { tier: 'Federal', use: 'Stage federal proposals against region-specific demographic mix' },
            ].map((t) => (
              <div key={t.tier} className="card">
                <div className="font-display font-bold text-lg">{t.tier}</div>
                <p className="mt-2 text-sm text-muted leading-relaxed">{t.use}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* THE WORKFLOW */}
      <section className="px-6 md:px-10 py-24 border-t border-edge">
        <div className="max-w-6xl mx-auto">
          <div className="label mb-3">How it flows</div>
          <h2 className="font-display font-bold text-3xl md:text-5xl tracking-tight max-w-3xl">
            One upload. The whole campaign workshop.
          </h2>

          <div className="mt-12 grid md:grid-cols-4 gap-3 text-sm">
            <Flow icon={<GitBranch className="w-4 h-4" />} step="01" label="Upload policy PDF" />
            <Flow icon={<Globe2 className="w-4 h-4" />} step="02" label="Simulate + map + graph" />
            <Flow icon={<Users className="w-4 h-4" />} step="03" label="Talk to constituents" />
            <Flow icon={<Megaphone className="w-4 h-4" />} step="04" label="Post + measure" />
          </div>
        </div>
      </section>

      {/* BUILT ON */}
      <section id="built-on" className="px-6 md:px-10 py-24 border-t border-edge">
        <div className="max-w-6xl mx-auto">
          <div className="label mb-3">Under the hood</div>
          <h2 className="font-display font-bold text-3xl md:text-5xl tracking-tight max-w-3xl">
            An eleven-agent system, not a wrapper.
          </h2>
          <p className="mt-6 text-lg text-muted max-w-3xl">
            ChatGPT can roleplay one voter. We coordinate 140 across seven demographics, run six rounds of opinion drift between them, take real actions in the world, and leave each cluster as a discoverable agent you can drill into.
          </p>

          <div className="mt-12 card font-mono text-sm leading-relaxed text-muted overflow-auto">
{`USER (chat or web)
  │
  ▼  Phase 1: graphrag agent           extract entities, relationships, populations
  ▼  Phase 2: env-config agent         pick clusters + simulation parameters
  ▼  Phase 3: 7 cluster agents         parallel sentiment simulations
  ▼  Phase 4: report agent             markdown decision brief
  ▼  Phase 5: map agent                3D Mapbox impact globe
  ▼  Phase 6: social-media drafts      pre-loaded tweet / reddit / facebook posts
  │
  ▼
RESULT: brief + map URL + cluster chat handles + drafts + dashboard`}
          </div>

          <div className="mt-12 grid md:grid-cols-3 gap-6 text-sm">
            <Tech name="Fetch.ai" desc="uagents framework + Agentverse mailboxes + ASI:1 LLM throughout" />
            <Tech name="Composio" desc="Twitter / Reddit / Facebook posting via OAuth-authorized integrations" />
            <Tech name="Stripe" desc="Pay-to-post protocol with embedded checkout in chat" />
            <Tech name="Mapbox" desc="3D globe with cluster impact zones, color-coded by sentiment" />
            <Tech name="D3.js" desc="Force-directed knowledge graphs of stakeholders + relationships" />
            <Tech name="Nominatim" desc="Free geocoding for any policy location worldwide" />
          </div>
        </div>
      </section>

      {/* CTA */}
      <section className="px-6 md:px-10 py-32 border-t border-edge">
        <div className="max-w-4xl mx-auto text-center">
          <h2 className="font-display font-bold text-4xl md:text-6xl tracking-tighter">
            See how your campaign lands<br />before you announce it.
          </h2>
          <p className="mt-6 text-xl text-muted max-w-2xl mx-auto">
            Upload a PDF, get the entire toolbox loaded around it in 90 seconds. No signup, no credit card.
          </p>
          <Link to="/run" className="btn-primary text-base px-8 py-4 mt-10">
            <Wrench className="w-4 h-4" />
            Open the toolbox
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      </section>

      <footer className="px-6 md:px-10 py-10 border-t border-edge text-sm text-dim flex flex-wrap items-center justify-between gap-4">
        <div>Stump · Built on Fetch.ai · ASI:1 + Composio + Stripe + Mapbox</div>
        <div>For anyone running for office · 2026</div>
      </footer>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="font-display font-bold text-3xl md:text-4xl tracking-tight">{value}</div>
      <div className="label mt-1">{label}</div>
    </div>
  );
}

function Tool({
  n,
  tag,
  icon,
  title,
  body,
}: {
  n: number;
  tag: string;
  icon: React.ReactNode;
  title: string;
  body: string;
}) {
  return (
    <div className="card group hover:border-accent/30 transition-all">
      <div className="flex items-center justify-between mb-4">
        <div className="w-10 h-10 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
          {icon}
        </div>
        <div className="flex items-center gap-2 font-mono text-[10px]">
          <span className="text-dim">0{n}</span>
          <span className="px-2 py-0.5 rounded-full bg-white/5 text-dim">{tag}</span>
        </div>
      </div>
      <div className="font-display font-bold text-xl tracking-tight">{title}</div>
      <p className="mt-3 text-sm text-muted leading-relaxed">{body}</p>
    </div>
  );
}

function Flow({ icon, step, label }: { icon: React.ReactNode; step: string; label: string }) {
  return (
    <div className="card flex items-center gap-3">
      <div className="w-8 h-8 rounded-md bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
        {icon}
      </div>
      <div>
        <div className="font-mono text-[10px] text-dim">{step}</div>
        <div className="font-display font-semibold text-sm">{label}</div>
      </div>
    </div>
  );
}

function Tech({ name, desc }: { name: string; desc: string }) {
  return (
    <div className="card">
      <div className="font-display font-bold text-base">{name}</div>
      <p className="mt-2 text-sm text-muted leading-relaxed">{desc}</p>
    </div>
  );
}
