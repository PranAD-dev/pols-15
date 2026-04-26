import type { ClusterReport } from '@/lib/api';

const VERDICTS = [
  { min: 0.5, label: 'Strongly supportive', color: 'text-emerald-400', bg: 'bg-emerald-400/10', border: 'border-emerald-400/20' },
  { min: 0.15, label: 'Supportive', color: 'text-emerald-300', bg: 'bg-emerald-300/10', border: 'border-emerald-300/20' },
  { min: -0.15, label: 'Split', color: 'text-amber-300', bg: 'bg-amber-300/10', border: 'border-amber-300/20' },
  { min: -0.5, label: 'Skeptical', color: 'text-orange-400', bg: 'bg-orange-400/10', border: 'border-orange-400/20' },
  { min: -1.1, label: 'Strongly opposed', color: 'text-red-400', bg: 'bg-red-400/10', border: 'border-red-400/20' },
];

export default function ClusterCard({ report }: { report: ClusterReport }) {
  const v = VERDICTS.find((x) => report.final_sentiment >= x.min)!;
  const split = report.faction_split || {};
  const support = (split.support ?? 0) * 100;
  const oppose = (split.oppose ?? 0) * 100;
  const neutral = (split.neutral ?? 0) * 100;
  const topPost = report.sample_posts?.[0];

  return (
    <div className="card group hover:border-white/15 transition-all">
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <div className="font-display font-bold text-lg tracking-tight">{report.cluster_label}</div>
          <div className={`mt-1 inline-block px-2.5 py-1 rounded-md text-xs font-medium border ${v.bg} ${v.border} ${v.color}`}>
            {v.label}
          </div>
        </div>
      </div>

      {/* Faction split bar */}
      <div className="flex h-1.5 rounded-full overflow-hidden bg-white/5 mb-4">
        {support > 0 && <div style={{ width: `${support}%` }} className="bg-emerald-400/70" />}
        {neutral > 0 && <div style={{ width: `${neutral}%` }} className="bg-amber-300/70" />}
        {oppose > 0 && <div style={{ width: `${oppose}%` }} className="bg-red-400/70" />}
      </div>
      <div className="flex justify-between text-[10px] font-mono text-dim mb-4">
        <span>support {support.toFixed(0)}%</span>
        <span>neutral {neutral.toFixed(0)}%</span>
        <span>oppose {oppose.toFixed(0)}%</span>
      </div>

      {/* Sample voice */}
      {topPost && (
        <blockquote className="border-l-2 border-accent/40 pl-3 text-sm text-muted leading-relaxed italic">
          "{topPost.text}"
          <div className="text-[10px] font-mono text-dim mt-2 not-italic">— {topPost.persona_label}</div>
        </blockquote>
      )}

      {/* Dominant arguments */}
      {!!report.dominant_arguments?.length && (
        <div className="mt-4 pt-4 border-t border-edge">
          <div className="label mb-2">Top concerns</div>
          <ul className="space-y-1.5 text-sm text-muted">
            {report.dominant_arguments.slice(0, 3).map((a, i) => (
              <li key={i} className="flex gap-2">
                <span className="text-dim">·</span>
                <span>{a}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
