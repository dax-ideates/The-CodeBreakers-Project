import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { ArrowUpRight, Moon, Scale, Sun } from 'lucide-react';
import { Home } from './components/Home';
import { Workspace } from './components/Workspace';

type Route = '/' | '/workspace';

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));
  const main = useRef<HTMLElement>(null);
  const moved = useRef(false);
  const workspace = path === '/workspace';
  const home = path === '/';

  useEffect(() => {
    function onPopState() {
      if (window.location.pathname === path) return;
      moved.current = true;
      setPath(window.location.pathname);
    }
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [path]);

  useEffect(() => {
    document.title = workspace ? 'Workspace · ClearClause' : 'ClearClause · Agreement reader';
    if (moved.current) {
      moved.current = false;
      window.scrollTo(0, 0);
      main.current?.focus({ preventScroll: true });
    }
  }, [path, workspace]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    try {
      localStorage.setItem('clearclause-theme', dark ? 'dark' : 'light');
    } catch {}
  }, [dark]);

  function navigate(event: MouseEvent<HTMLAnchorElement>, next: Route) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.defaultPrevented) return;
    event.preventDefault();
    if (path === next) return;
    window.history.pushState(null, '', next);
    moved.current = true;
    setPath(next);
  }

  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="site-header">
        <div className="layout header-inner">
          <a href="/" className="brand" onClick={event => navigate(event, '/')}>
            <span className="brand-mark"><Scale size={19} aria-hidden="true" /></span>
            ClearClause<span className="brand-period" aria-hidden="true">.</span>
          </a>
          <nav aria-label="Main navigation">
            <a href="/" aria-current={home ? 'page' : undefined} onClick={event => navigate(event, '/')}>Home</a>
            <a href="/workspace" aria-current={workspace ? 'page' : undefined} onClick={event => navigate(event, '/workspace')}>Workspace</a>
            <button type="button" className="theme-button" onClick={() => setDark(!dark)}
              aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}>
              {dark ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
            </button>
          </nav>
        </div>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {home && <Home openWorkspace={event => navigate(event, '/workspace')} />}
        <div hidden={!workspace}><Workspace /></div>
        {!home && !workspace && (
          <section className="layout workspace-heading">
            <h1>Page not found</h1>
            <a href="/" className="primary-button" onClick={event => navigate(event, '/')}>
              Back to home <ArrowUpRight size={17} aria-hidden="true" />
            </a>
          </section>
        )}
      </main>
    </>
  );
}
