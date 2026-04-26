import { useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, FileUp, Loader2, FileText, MapPin } from 'lucide-react';
import * as pdfjsLib from 'pdfjs-dist';
// Vite worker import — pdfjs needs its worker pinned at build time.
// @ts-expect-error - vite ?url import
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import Nav from '@/components/Nav';
import { runSimulation } from '@/lib/api';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

const PHASES = [
  'Reading your policy…',
  'Extracting the stakeholder graph…',
  'Picking demographic clusters to simulate…',
  'Running 7 simulations in parallel…',
  'Synthesizing the decision brief…',
  'Building the 3D impact map…',
  'Drafting your social-media posts…',
];

export default function Run() {
  const nav = useNavigate();
  const [policyText, setPolicyText] = useState('');
  const [location, setLocation] = useState('');
  const [filename, setFilename] = useState('');
  const [running, setRunning] = useState(false);
  const [phaseIdx, setPhaseIdx] = useState(0);
  const [error, setError] = useState('');

  const onFile = useCallback(async (file: File) => {
    setFilename(file.name);
    setError('');
    if (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) {
      try {
        const buf = await file.arrayBuffer();
        const doc = await pdfjsLib.getDocument({ data: buf }).promise;
        let text = '';
        for (let i = 1; i <= doc.numPages; i++) {
          const page = await doc.getPage(i);
          const content = await page.getTextContent();
          text += content.items.map((it: any) => ('str' in it ? it.str : '')).join(' ') + '\n';
        }
        setPolicyText(text.trim().slice(0, 12000));
      } catch (e) {
        setError(`Couldn't read that PDF: ${(e as Error).message}`);
      }
    } else {
      const text = await file.text();
      setPolicyText(text.slice(0, 12000));
    }
  }, []);

  const onDrop = useCallback(
    (e: React.DragEvent<HTMLLabelElement>) => {
      e.preventDefault();
      const f = e.dataTransfer.files?.[0];
      if (f) onFile(f);
    },
    [onFile]
  );

  const submit = async () => {
    if (!policyText.trim()) {
      setError('Paste your policy or upload a PDF first.');
      return;
    }
    setError('');
    setRunning(true);
    setPhaseIdx(0);

    // Visual phase ticker — we don't get fine-grained progress from the orchestrator
    // (the call is one HTTP request that returns when the whole pipeline finishes),
    // so we animate the labels through a reasonable cadence to give the user
    // feedback. The actual phases run on the backend in parallel where possible.
    const ticker = setInterval(() => {
      setPhaseIdx((i) => Math.min(i + 1, PHASES.length - 1));
    }, 12000);

    try {
      const res = await runSimulation({
        policy_text: policyText,
        location: location || 'the United States',
      });
      clearInterval(ticker);
      nav(`/results/${res.session_id}`, { state: res });
    } catch (e) {
      clearInterval(ticker);
      setRunning(false);
      setError((e as Error).message);
    }
  };

  return (
    <div className="min-h-screen pt-24 pb-20 px-6 md:px-10">
      <Nav />

      {!running ? (
        <div className="max-w-3xl mx-auto">
          <div className="label">Step 1 — load a policy into the toolbox</div>
          <h1 className="font-display font-bold text-4xl md:text-5xl tracking-tighter mt-3">
            Drop a PDF, or paste the text.
          </h1>
          <p className="mt-4 text-muted text-lg max-w-2xl">
            Once your policy is loaded, every tool in the toolbox spins up around it — simulation, map, knowledge graph, constituent chat, post drafts, engagement dashboard. About 90 seconds.
          </p>

          <label
            onDragOver={(e) => e.preventDefault()}
            onDrop={onDrop}
            className="mt-10 block card border-dashed border-2 border-white/10 hover:border-accent/40 cursor-pointer transition-all p-12"
          >
            <input
              type="file"
              accept=".pdf,.txt,.md"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
            />
            <div className="flex flex-col items-center text-center gap-3">
              <FileUp className="w-8 h-8 text-accent" />
              <div className="font-display font-semibold text-lg">
                {filename ? `Loaded: ${filename}` : 'Drop a PDF, or click to choose'}
              </div>
              <p className="text-sm text-muted">PDF, .txt, or .md. Up to ~12,000 chars.</p>
            </div>
          </label>

          <div className="mt-8">
            <div className="label mb-2 flex items-center gap-2">
              <FileText className="w-3 h-3" />
              Policy text
            </div>
            <textarea
              value={policyText}
              onChange={(e) => setPolicyText(e.target.value)}
              rows={8}
              placeholder="Paste your policy here, or upload a PDF above…"
              className="w-full glass rounded-2xl p-5 text-sm font-mono leading-relaxed text-ink placeholder:text-dim focus:outline-none focus:border-accent/40 focus:bg-white/[0.05] transition-all"
            />
          </div>

          <div className="mt-6">
            <div className="label mb-2 flex items-center gap-2">
              <MapPin className="w-3 h-3" />
              Location (optional — defaults to the United States)
            </div>
            <input
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. San Jose, CA or Bay Area or Cambridge, MA"
              className="w-full glass rounded-xl px-5 py-3 text-sm text-ink placeholder:text-dim focus:outline-none focus:border-accent/40 focus:bg-white/[0.05] transition-all"
            />
          </div>

          {error && (
            <div className="mt-6 p-4 rounded-xl border border-red-500/30 bg-red-500/5 text-sm text-red-300">
              {error}
            </div>
          )}

          <div className="mt-10 flex items-center gap-3">
            <button onClick={submit} className="btn-primary text-base px-8 py-4">
              Spin up the toolbox
              <ArrowRight className="w-4 h-4" />
            </button>
            <span className="text-sm text-dim">~90 seconds · free · no signup</span>
          </div>
        </div>
      ) : (
        <div className="max-w-3xl mx-auto">
          <div className="label">Loading your toolbox</div>
          <h1 className="font-display font-bold text-4xl md:text-5xl tracking-tighter mt-3">
            Eleven agents are working on it.
          </h1>
          <p className="mt-4 text-muted text-lg max-w-2xl">
            Simulating reactions, building the map, drafting posts. 60-120 seconds. Don't close the tab — we'll redirect when the toolbox is ready.
          </p>

          <div className="mt-12 card">
            <div className="space-y-3">
              {PHASES.map((label, i) => (
                <div
                  key={label}
                  className={
                    'flex items-center gap-3 text-sm font-mono ' +
                    (i < phaseIdx
                      ? 'text-accent2'
                      : i === phaseIdx
                      ? 'text-accent'
                      : 'text-dim')
                  }
                >
                  {i < phaseIdx ? (
                    <span className="w-2 h-2 rounded-full bg-accent2" />
                  ) : i === phaseIdx ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <span className="w-2 h-2 rounded-full bg-white/15" />
                  )}
                  {label}
                </div>
              ))}
            </div>
          </div>

          {error && (
            <div className="mt-6 p-4 rounded-xl border border-red-500/30 bg-red-500/5 text-sm text-red-300">
              {error}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
