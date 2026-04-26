import { useParams } from 'react-router-dom';
import { Activity, Heart, MessageSquare, Repeat2, TrendingUp } from 'lucide-react';
import Nav from '@/components/Nav';

export default function Dashboard() {
  const { sessionId } = useParams();

  return (
    <div className="min-h-screen pt-24 pb-20 px-6 md:px-10">
      <Nav />
      <div className="max-w-7xl mx-auto">
        <div className="label">Live engagement dashboard</div>
        <h1 className="font-display font-bold text-3xl md:text-5xl tracking-tighter mt-3">
          How people resonate.
        </h1>
        <p className="mt-4 text-muted text-lg max-w-2xl">
          Real engagement metrics on the post you just published — pulled from Twitter, Reddit, and Facebook via Composio.
        </p>

        <div className="mt-12 grid grid-cols-2 md:grid-cols-4 gap-4">
          <MetricCard label="Impressions" value="—" icon={<TrendingUp className="w-4 h-4" />} delta="—" />
          <MetricCard label="Likes / upvotes" value="—" icon={<Heart className="w-4 h-4" />} delta="—" />
          <MetricCard label="Replies" value="—" icon={<MessageSquare className="w-4 h-4" />} delta="—" />
          <MetricCard label="Reposts / shares" value="—" icon={<Repeat2 className="w-4 h-4" />} delta="—" />
        </div>

        <div className="mt-8 grid lg:grid-cols-2 gap-6">
          <div className="card">
            <div className="label flex items-center gap-2">
              <Activity className="w-3 h-3" />
              Predicted vs. actual sentiment
            </div>
            <h3 className="font-display font-bold text-lg mt-2">
              The clusters you simulated, vs. the people actually replying
            </h3>
            <p className="text-sm text-muted mt-3 leading-relaxed">
              We compare each demographic cluster's predicted sentiment against the sentiment of real replies on your posted content, classified into the same cluster archetypes. Wide deltas tell you where your simulation under-estimated reaction.
            </p>
            <div className="mt-6 h-48 rounded-xl border border-dashed border-edge flex items-center justify-center text-sm text-dim">
              Awaiting reactions… (post published agents will populate this in real time)
            </div>
          </div>

          <div className="card">
            <div className="label">Recent reactions stream</div>
            <h3 className="font-display font-bold text-lg mt-2">Live replies, classified</h3>
            <p className="text-sm text-muted mt-3 leading-relaxed">
              Each incoming reply gets sentiment-scored and matched to the closest demographic cluster archetype, so you see not just "what they said" but "which voter group is actually reacting."
            </p>
            <div className="mt-6 h-48 rounded-xl border border-dashed border-edge flex items-center justify-center text-sm text-dim">
              Awaiting reactions…
            </div>
          </div>
        </div>

        <div className="mt-8 card text-sm text-muted">
          <div className="label mb-2">Session</div>
          <code className="font-mono text-xs">{sessionId}</code>
        </div>
      </div>
    </div>
  );
}

function MetricCard({
  label,
  value,
  icon,
  delta,
}: {
  label: string;
  value: string;
  icon: React.ReactNode;
  delta: string;
}) {
  return (
    <div className="card">
      <div className="flex items-center justify-between">
        <div className="label">{label}</div>
        <div className="text-muted">{icon}</div>
      </div>
      <div className="font-display font-bold text-3xl tracking-tight mt-3">{value}</div>
      <div className="text-xs text-dim mt-1">{delta}</div>
    </div>
  );
}
