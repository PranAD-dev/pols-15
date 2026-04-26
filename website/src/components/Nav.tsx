import { Link } from 'react-router-dom';

export default function Nav() {
  return (
    <nav className="fixed top-0 inset-x-0 z-30 px-6 md:px-10 py-4 flex items-center justify-between border-b border-edge bg-bg/70 backdrop-blur-xl">
      <Link to="/" className="flex items-center gap-2.5">
        <div className="w-7 h-7 rounded-md border border-white/15 bg-white/[0.03] flex items-center justify-center font-display font-bold text-ink text-sm">
          S
        </div>
        <span className="font-display font-bold text-lg tracking-tight">Stump</span>
      </Link>
      <div className="hidden md:flex items-center gap-1 text-sm text-muted">
        <Link to="/" className="px-3 py-1.5 rounded-md hover:text-ink hover:bg-white/[0.03]">How it works</Link>
        <a href="#features" className="px-3 py-1.5 rounded-md hover:text-ink hover:bg-white/[0.03]">Features</a>
        <a href="#built-on" className="px-3 py-1.5 rounded-md hover:text-ink hover:bg-white/[0.03]">Built on</a>
      </div>
      <Link to="/run" className="btn-primary">
        Open the toolbox
      </Link>
    </nav>
  );
}
