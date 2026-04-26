import { useEffect, useState } from 'react';
import { useParams, useLocation } from 'react-router-dom';
import { Twitter, MessageCircle, Facebook } from 'lucide-react';
import Nav from '@/components/Nav';
import type { SimulationState } from '@/lib/api';

interface Drafts {
  twitter_draft: string;
  reddit_title: string;
  reddit_body: string;
  facebook_draft: string;
}

export default function Post() {
  const { sessionId } = useParams();
  const loc = useLocation();
  const stateFromNav = (loc.state as SimulationState | null) ?? null;
  const [drafts, setDrafts] = useState<Drafts | null>(null);

  useEffect(() => {
    // Drafts live on the social-media-agent's sidecar, keyed by user_address.
    // For website-driven posts we'll need to either expose them via a new
    // endpoint or pass them through from the orchestrator response. For now,
    // pull from the nav state if present, else show the connect-and-DM CTA.
    if (stateFromNav) {
      // The /run response could include drafts — if so, pull them. For the
      // initial wiring we rely on the user DMing @social-media-agent on ASI:1.
      setDrafts(null);
    }
  }, [stateFromNav]);

  return (
    <div className="min-h-screen pt-24 pb-20 px-6 md:px-10">
      <Nav />
      <div className="max-w-5xl mx-auto">
        <div className="label">Post & pressure-test</div>
        <h1 className="font-display font-bold text-3xl md:text-5xl tracking-tighter mt-3">
          Take it public.
        </h1>
        <p className="mt-4 text-muted text-lg max-w-2xl">
          We've drafted a tweet, a Reddit post, and a Facebook post tailored to your position. $1 per platform via Stripe — your accounts already wired through Composio.
        </p>

        <div className="mt-12 grid md:grid-cols-3 gap-4">
          <PlatformCard
            platform="Twitter / X"
            icon={<Twitter className="w-4 h-4" />}
            content={drafts?.twitter_draft || 'Draft loading on social-media-agent…'}
            constraint="≤ 280 chars"
          />
          <PlatformCard
            platform="Reddit"
            icon={<MessageCircle className="w-4 h-4" />}
            content={
              drafts
                ? `${drafts.reddit_title}\n\n${drafts.reddit_body}`
                : 'Draft loading on social-media-agent…'
            }
            constraint="r/politics · title ≤ 300 · body ≥ 10"
          />
          <PlatformCard
            platform="Facebook"
            icon={<Facebook className="w-4 h-4" />}
            content={drafts?.facebook_draft || 'Draft loading on social-media-agent…'}
            constraint="Page post"
          />
        </div>

        <div className="mt-8 card">
          <div className="label">How posting works</div>
          <p className="mt-3 text-sm text-muted leading-relaxed max-w-3xl">
            Each post triggers a Stripe Checkout in your ASI:1 chat. Pay $1 with the test card{' '}
            <code className="font-mono text-xs px-1.5 py-0.5 rounded bg-white/5 border border-edge">
              4242 4242 4242 4242
            </code>{' '}
            — once payment clears, the agent posts to your authorized account via Composio and returns the post URL. From there the dashboard tracks engagement.
          </p>
          <div className="mt-5 flex gap-3 text-sm">
            <a
              href="https://asi1.ai"
              target="_blank"
              rel="noreferrer"
              className="btn-primary"
            >
              Open ASI:1 to post
            </a>
            <span className="text-dim self-center">
              Address: <span className="font-mono">@social-media-agent</span> — say "show drafts" to start.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

function PlatformCard({
  platform,
  icon,
  content,
  constraint,
}: {
  platform: string;
  icon: React.ReactNode;
  content: string;
  constraint: string;
}) {
  return (
    <div className="card flex flex-col">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
            {icon}
          </div>
          <div className="font-display font-semibold">{platform}</div>
        </div>
        <span className="text-[10px] font-mono text-dim">{constraint}</span>
      </div>
      <div className="flex-1 text-sm text-muted leading-relaxed whitespace-pre-wrap min-h-[140px]">
        {content}
      </div>
      <div className="mt-4 pt-3 border-t border-edge text-[11px] text-dim">
        $1 via Stripe · routed through Composio
      </div>
    </div>
  );
}
