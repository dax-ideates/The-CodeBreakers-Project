import { useEffect, useRef, type MouseEventHandler } from 'react';
import { ArrowUpRight, FileText, Link2, MessageSquareText, Quote, ScanText } from 'lucide-react';

const features = [
  { icon: FileText, title: 'Bring your document', text: 'Start with a text-based PDF or a supported public webpage.' },
  { icon: MessageSquareText, title: 'Ask in your own words', text: 'Get an answer about your document, then ask a follow-up in the same chat.' },
  { icon: ScanText, title: 'Read the source', text: 'Follow citations to the relevant PDF page or open the cited webpage.' },
];

export function Home({ openWorkspace }: { openWorkspace: MouseEventHandler<HTMLAnchorElement> }) {
  const featuresSection = useRef<HTMLElement>(null);

  useEffect(() => {
    const section = featuresSection.current;
    if (!section || !('IntersectionObserver' in window) ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        section.classList.add('section-entered');
        observer.disconnect();
      }
    }, { threshold: 0.15 });
    observer.observe(section);
    return () => observer.disconnect();
  }, []);

  return (
    <div className="layout home">
      <section className="hero" aria-labelledby="home-heading">
        <div className="hero-copy">
          <h1 id="home-heading">Know what you’re <em>agreeing to.</em></h1>
          <p>Ask questions about an agreement and see where the answers come from, one clause at a time.</p>
          <a className="primary-button hero-cta" href="/workspace" onClick={openWorkspace}>
            Open workspace <ArrowUpRight size={18} aria-hidden="true" />
          </a>
        </div>
        <figure className="example">
          <figcaption><span className="example-dot" aria-hidden="true" /> Example answer and citation</figcaption>
          <div className="example-sheet">
            <div className="example-file">
              <span className="example-icon"><FileText size={21} aria-hidden="true" /></span>
              <div><strong>Sample lease</strong><span>PDF agreement</span></div>
            </div>
            <p className="example-question">How much notice do I need to give?</p>
            <div className="example-answer">
              <Quote size={18} aria-hidden="true" />
              <p>The lease requires at least 30 days’ written notice before you move out. <span className="example-cite">S1</span></p>
            </div>
            <div className="example-source">
              <Link2 size={16} aria-hidden="true" />
              <span>Section 8 · Ending the lease</span>
              <span>Page 4</span>
            </div>
          </div>
        </figure>
      </section>
      <section className="features" ref={featuresSection} aria-labelledby="features-heading">
        <h2 id="features-heading">From document to answer</h2>
        <ul className="feature-grid">
          {features.map(({ icon: Icon, title, text }) => (
            <li key={title}>
              <span className="feature-icon"><Icon size={22} aria-hidden="true" /></span>
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
