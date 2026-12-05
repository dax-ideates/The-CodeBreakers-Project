import { useEffect, useRef, type MouseEventHandler } from 'react';
import { ArrowDown, ArrowUpRight, Database, FileInput, FileText, Link2, Quote } from 'lucide-react';
import { SampleAgreement } from './SampleAgreement';
import './home.css';

const pipeline = [
  {
    icon: FileInput,
    title: 'Extract the text',
    detail: 'ClearClause reads the text and page numbers from a PDF. For a supported public webpage, Olostep returns its text as Markdown.',
  },
  {
    icon: Database,
    title: 'Find relevant passages',
    detail: 'ClearClause splits the text into chunks and indexes them in Chroma. It combines keyword and vector search and reranks results within the selected document.',
  },
  {
    icon: Quote,
    title: 'Answer from the excerpts',
    detail: 'Gemini receives the question and retrieved excerpts, along with relevant chat history for follow-ups. ClearClause checks that the citation labels point to those excerpts.',
  },
];

export function Home({ openWorkspace }: { openWorkspace: MouseEventHandler<HTMLAnchorElement> }) {
  const story = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const content = story.current;
    if (!content || !('IntersectionObserver' in window) ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const belowFold = Array.from(content.querySelectorAll<HTMLElement>('[data-story-reveal]'))
      .filter(element => element.getBoundingClientRect().top >= window.innerHeight);

    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting || entry.intersectionRatio < 0.1 || !(entry.target instanceof HTMLElement)) continue;
        entry.target.dataset.storyMotion = 'shown';
        observer.unobserve(entry.target);
      }
    }, { threshold: 0.1 });

    for (const element of belowFold) {
      element.dataset.storyMotion = 'pending';
      observer.observe(element);
    }

    return () => {
      observer.disconnect();
      for (const element of belowFold) delete element.dataset.storyMotion;
    };
  }, []);

  return (
    <div className="layout home">
      <section className="hero" aria-labelledby="home-heading">
        <div className="hero-copy">
          <h1 id="home-heading">Know what you’re <em>agreeing to.</em></h1>
          <p>Get a plain-language answer about an agreement, then read the clause it came from.</p>
          <div className="hero-actions">
            <a className="primary-button hero-cta" href="/workspace" onClick={openWorkspace}>
              Open workspace <ArrowUpRight size={18} aria-hidden="true" />
            </a>
            <a className="story-link" href="#sample-demo">Try an example <ArrowDown size={16} aria-hidden="true" /></a>
          </div>
        </div>
        <figure className="example">
          <figcaption><span className="example-dot" aria-hidden="true" /> Example answer and citation</figcaption>
          <div className="example-sheet">
            <div className="example-file">
              <span className="story-icon"><FileText size={21} aria-hidden="true" /></span>
              <div><strong>Juniper Studio</strong><span>Fictional membership agreement</span></div>
            </div>
            <p className="example-question">How much notice do I need to give?</p>
            <div className="example-answer">
              <Quote size={18} aria-hidden="true" />
              <p>Give written notice at least <strong>30 calendar days</strong> before your next renewal date.</p>
            </div>
            <div className="example-source">
              <Link2 size={16} aria-hidden="true" />
              <span>4.1 Standard notice</span>
              <span>Page 2</span>
            </div>
          </div>
        </figure>
      </section>

      <div className="product-story" ref={story}>
        <section className="story-chapter intake-chapter" aria-labelledby="intake-heading">
          <div className="story-intro" data-story-reveal>
            <p className="chapter-number"><span>01</span> Add a source</p>
            <h2 id="intake-heading">Start with the agreement you have.</h2>
            <p>Choose a file or paste a supported public link. Each workspace conversation uses one source.</p>
          </div>
          <figure className="intake-preview" data-story-reveal>
            <figcaption>Intake preview</figcaption>
            <div className="intake-example">
              <span className="story-icon"><FileText size={21} aria-hidden="true" /></span>
              <div><h3>Text-based PDF</h3><p>One file, up to 20 MB.</p></div>
              <code>juniper-membership.pdf</code>
            </div>
            <div className="intake-example">
              <span className="story-icon"><Link2 size={21} aria-hidden="true" /></span>
              <div><h3>Public webpage</h3><p>An HTTPS link from a supported site.</p></div>
              <code>https://example.org/membership-terms</code>
            </div>
          </figure>
        </section>

        <section id="sample-demo" className="story-chapter demo-chapter" aria-labelledby="demo-heading">
          <div className="story-intro" data-story-reveal>
            <p className="chapter-number"><span>02</span> Question and evidence</p>
            <h2 id="demo-heading">Ask a question. Open the clause.</h2>
            <p>Try the notice rule, the exception for a fee increase, or a question the example can’t answer.</p>
          </div>
          <div data-story-reveal><SampleAgreement /></div>
          <p className="story-caption">In the workspace, PDF citations open the cited page and web citations open the source URL. You can ask follow-up questions in the same conversation.</p>
        </section>

        <section className="story-chapter pipeline-chapter" aria-labelledby="pipeline-heading">
          <div className="story-intro" data-story-reveal>
            <p className="chapter-number"><span>03</span> Under the hood</p>
            <h2 id="pipeline-heading">From source text to cited answer.</h2>
            <p>The answer starts with passages from the agreement you added.</p>
          </div>
          <ol className="story-pipeline" role="list">
            {pipeline.map(({ icon: Icon, title, detail }) => (
              <li key={title} data-story-reveal>
                <span className="story-icon"><Icon size={20} aria-hidden="true" /></span>
                <div><h3>{title}</h3><p>{detail}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section className="story-closing" aria-labelledby="closing-heading" data-story-reveal>
          <div>
            <p className="chapter-number"><span>04</span> Your agreement</p>
            <h2 id="closing-heading">Bring a clause you want to understand.</h2>
            <p>Upload a PDF or import a supported public webpage to start.</p>
          </div>
          <a className="primary-button hero-cta" href="/workspace" onClick={openWorkspace}>
            Upload a document <ArrowUpRight size={18} aria-hidden="true" />
          </a>
        </section>
      </div>
    </div>
  );
}
