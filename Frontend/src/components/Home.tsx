import { useEffect, useRef, type MouseEventHandler } from 'react';
import { ArrowDown, ArrowRight, ArrowUpRight, FileText, Link2, MessageSquareText, Quote, ScanText, Search } from 'lucide-react';

const steps = ['Add a PDF or public link', 'Ask about a term', 'Open the cited source'];

const features = [
  {
    icon: FileText,
    label: 'PDF and webpage intake',
    title: 'Start with the agreement you have',
    text: 'Upload one text-based PDF up to 20 MB, or paste an HTTPS link to a supported public webpage.',
  },
  {
    icon: MessageSquareText,
    label: 'Questions and follow-ups',
    title: 'Ask in your own words',
    text: 'Start with a question like “When can I cancel?” Then ask a follow-up in the same conversation to get more detail.',
  },
  {
    icon: ScanText,
    label: 'Cited evidence',
    title: 'Go back to the source',
    text: 'Open a citation to jump to the relevant page of your PDF or visit the cited webpage. Web citations can also show a heading and excerpt.',
  },
];

export function Home({ openWorkspace }: { openWorkspace: MouseEventHandler<HTMLAnchorElement> }) {
  const featureGrid = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const grid = featureGrid.current;
    if (!grid || !('IntersectionObserver' in window) ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const cards = Array.from(grid.children).filter((card): card is HTMLLIElement =>
      card instanceof HTMLLIElement && card.getBoundingClientRect().top >= window.innerHeight
    );
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting || !(entry.target instanceof HTMLLIElement)) continue;
        entry.target.dataset.reveal = 'shown';
        observer.unobserve(entry.target);
      }
    }, { threshold: 0.15 });

    for (const card of cards) {
      card.dataset.reveal = 'pending';
      observer.observe(card);
    }
    return () => {
      observer.disconnect();
      for (const card of cards) delete card.dataset.reveal;
    };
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
      <section className="workflow" aria-labelledby="workflow-heading">
        <h2 id="workflow-heading">How it works</h2>
        <ol>
          {steps.map((step, index) => (
            <li key={step}>
              <span>{step}</span>
              {index < steps.length - 1 && (
                <span className="workflow-arrow" aria-hidden="true"><ArrowRight size={18} /><ArrowDown size={18} /></span>
              )}
            </li>
          ))}
        </ol>
      </section>
      <section className="features" aria-labelledby="features-heading">
        <h2 id="features-heading">From document to answer</h2>
        <ul className="feature-grid" ref={featureGrid}>
          {features.map(({ icon: Icon, label, title, text }) => (
            <li key={title}>
              <div className="feature-label">
                <span className="feature-icon"><Icon size={21} aria-hidden="true" /></span>
                <span>{label}</span>
              </div>
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ul>
      </section>
      <section className="evidence-note" aria-labelledby="evidence-note-heading">
        <span className="feature-icon"><Search size={22} aria-hidden="true" /></span>
        <div>
          <h2 id="evidence-note-heading">When the excerpts don’t answer</h2>
          <p>ClearClause can tell you when it couldn’t answer from the excerpts it found. It also flags answers with claims it couldn’t verify against the sources.</p>
        </div>
        <a className="evidence-cta" href="/workspace" onClick={openWorkspace}>
          Review an agreement <ArrowUpRight size={17} aria-hidden="true" />
        </a>
      </section>
    </div>
  );
}
