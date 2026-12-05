import { useId, useRef, useState } from 'react';
import { ArrowUpRight, CalendarClock, ChevronRight, LoaderCircle, Network, ScanLine } from 'lucide-react';
import { requestAtlas, type IndexedDocument, type Language } from '../api';
import type { AtlasGraph, AtlasNode, AtlasResult, AtlasSource } from '../atlas';
import { AtlasCanvas } from './AtlasCanvas';
import { AtlasResearch } from './AtlasResearch';
import { safeWebUrl } from './SourcePanel';
import './atlas.css';

type ActiveDocument = IndexedDocument & { pdfUrl: string };

function Evidence({ sources, document }: { sources: AtlasSource[]; document: ActiveDocument }) {
  return <ul className="atlas-evidence">
    {sources.filter(source => source.document_id === document.document_id).map((source, index) => {
      const href = source.source_type === 'web' ? safeWebUrl(source.source_url) :
        document.pdfUrl && source.page ? `${document.pdfUrl}#page=${source.page}` : null;
      const label = source.page ? `PDF page ${source.page}` : source.heading || source.title || 'Source webpage';
      return <li key={`${source.id}-${index}`}>
        {href ? <a href={href} target="_blank" rel="noopener noreferrer">{label} <ArrowUpRight size={13} /></a> :
          <strong>{label}</strong>}
        <blockquote>{source.excerpt}</blockquote>
      </li>;
    })}
  </ul>;
}

function ancestorPath(node: AtlasNode, byId: Map<string, AtlasNode>) {
  const result = [node];
  let cursor = node;
  while (cursor.parent_id) {
    const parent = byId.get(cursor.parent_id);
    if (!parent) break;
    result.unshift(parent);
    cursor = parent;
  }
  return result;
}

function AtlasTimeline({ graph, document }: { graph: AtlasGraph; document: ActiveDocument }) {
  return <details className="atlas-timeline">
    <summary><CalendarClock size={18} /> Legal timeline</summary>
    {graph.timeline.length === 0 && <p>No dates or time periods were identified in the reviewed excerpts.</p>}
    {(['absolute', 'relative'] as const).map(type => {
      const events = graph.timeline.filter(event => event.timing_type === type);
      return events.length > 0 && <div key={type} className="atlas-time-group">
        <h3>{type === 'absolute' ? 'Calendar dates' : 'Relative time periods'}</h3>
        {events.map((event, index) => <details key={index}>
          <summary><strong>{event.title}</strong><span>{event.timing}</span></summary>
          <p>{event.description}</p>
          <Evidence sources={event.citations} document={document} />
        </details>)}
      </div>;
    })}
  </details>;
}

export function DocumentAtlas({ document, language }: { document: ActiveDocument; language: Language }) {
  const [result, setResult] = useState<AtlasResult | null>(null);
  const [selected, setSelected] = useState('');
  const [focus, setFocus] = useState('');
  const [expanded, setExpanded] = useState(new Set<string>());
  const [working, setWorking] = useState<string | null>(null);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const atlas = useRef<HTMLElement>(null);
  const heading = useId();
  const graph = result?.graph;
  const byId = new Map(graph?.nodes.map(node => [node.id, node]));
  const root = byId.get(graph?.root_id ?? '');
  const viewed = byId.get(selected);
  const focused = byId.get(focus) ?? root;
  const children = new Map<string, AtlasNode[]>();
  graph?.nodes.forEach(node => {
    if (!node.parent_id) return;
    const siblings = children.get(node.parent_id) ?? [];
    siblings.push(node);
    children.set(node.parent_id, siblings);
  });

  async function generate(node?: AtlasNode) {
    if (inFlight.current) return;
    inFlight.current = true;
    setWorking(node?.id ?? 'overview');
    setError('');
    try {
      const next = await requestAtlas(document, language, node?.id);
      setResult(next);
      if (node) setExpanded(previous => new Set([...previous, node.id]));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Atlas is unavailable. Try again.');
    } finally {
      inFlight.current = false;
      setWorking(null);
    }
  }

  function reveal(node: AtlasNode) {
    const path = ancestorPath(node, byId);
    setExpanded(previous => new Set([...previous, ...path.slice(0, -1).map(parent => parent.id)]));
    setSelected(node.id);
    if (focused && !path.some(parent => parent.id === focused.id)) setFocus('');
  }

  function toggleBranch(node: AtlasNode) {
    setExpanded(previous => {
      const next = new Set(previous);
      if (next.has(node.id)) next.delete(node.id);
      else next.add(node.id);
      return next;
    });
  }

  const crumbs = viewed ? ancestorPath(viewed, byId) : root ? [root] : [];
  const connected = graph?.edges.filter(edge => edge.type === 'legal' &&
    [edge.source_id, edge.target_id].includes(viewed?.id ?? '')) ?? [];
  const canExpand = !!result && result.requests_used < result.request_limit;
  const originalSource = document.pdfUrl || safeWebUrl(document.source_url);
  const cardSources = viewed ? [...new Map(
    [...viewed.citations, ...viewed.details.flatMap(detail => detail.citations)].map(source => [source.id, source]),
  ).values()] : [];

  return <section ref={atlas} className="panel atlas-panel" aria-labelledby={heading}>
    <header className="atlas-header">
      <span className="atlas-mark" aria-hidden="true"><Network size={25} /></span>
      <div>
        <p className="atlas-brand">ClearClause Atlas</p>
        <h2 id={heading}>Explore your document visually.</h2>
        <p>Follow the people, responsibilities, and provisions in this document. Open a topic for a short explanation.</p>
      </div>
      {!graph && <button type="button" className="primary-button" disabled={!!working} onClick={() => void generate()}>
        {working && <LoaderCircle className="animate-spin" size={17} aria-hidden="true" />}
        {working ? 'Generating Atlas.' : 'Generate Atlas'}
      </button>}
    </header>
    {error && (graph ? <p role="alert" className="feedback-error atlas-error">{error}</p> :
      <div className="atlas-unavailable" role="status">
        <h3>Document map unavailable</h3>
        <p>{error}</p>
        {originalSource && <a className="atlas-action" href={originalSource} target="_blank" rel="noopener noreferrer">
          {document.pdfUrl ? 'Open uploaded PDF' : 'Read original webpage'} <ArrowUpRight size={13} />
        </a>}
      </div>)}
    {graph && focused && root && <>
      <div className="atlas-navigation">
        <nav aria-label="Atlas breadcrumb"><ol>
          {crumbs.map((node, index) => <li key={node.id}>
            {index > 0 && <ChevronRight size={13} aria-hidden="true" />}
            <button type="button" aria-current={node.id === crumbs.at(-1)?.id ? 'location' : undefined}
              onClick={() => reveal(node)}>{node.label}</button>
          </li>)}
        </ol></nav>
        <button className="atlas-action" type="button" onClick={() => {
          setSelected(''); setFocus(''); setExpanded(new Set());
        }}>Document overview</button>
      </div>
      <AtlasCanvas key={focused.id} graph={graph} root={focused} selected={selected} expanded={expanded}
        children={children} onChoose={node => setSelected(node.id)} onClose={() => setSelected('')}
        card={viewed && <>
          {viewed.takeaway && <p className="atlas-takeaway">{viewed.takeaway}</p>}
          {viewed.description !== viewed.takeaway && <p>{viewed.description}</p>}
          {viewed.clause && <p className="atlas-clause">{viewed.clause}</p>}
          {!!viewed.details.length && <dl className="atlas-card-details">
            {viewed.details.map((detail, index) => <div key={index}>
              <dt>{detail.question}</dt><dd>{detail.answer}</dd>
            </div>)}
          </dl>}
          <details className="atlas-card-source">
            <summary>View source</summary>
            <Evidence sources={cardSources} document={document} />
          </details>
          <div className="atlas-inspector-actions">
            {viewed.id !== focused.id && !!children.get(viewed.id)?.length && <button
              type="button" className="atlas-action" aria-expanded={expanded.has(viewed.id)}
              onClick={() => toggleBranch(viewed)}>
              {expanded.has(viewed.id) ? 'Collapse branch' : 'Expand branch'}
            </button>}
            {viewed.id !== root.id && !!children.get(viewed.id)?.length && <button
              type="button" className="atlas-action" aria-pressed={focus === viewed.id}
              onClick={() => setFocus(focus === viewed.id ? '' : viewed.id)}>
              {focus === viewed.id ? 'Exit focus' : 'Focus on this branch'}
            </button>}
            {viewed.expansion === 'available' && <button type="button" className="atlas-action"
              disabled={!!working || !canExpand} onClick={() => void generate(viewed)}>
              {working === viewed.id ? <LoaderCircle size={14} className="animate-spin" aria-hidden="true" /> : <ScanLine size={14} />}
              {working === viewed.id ? 'Exploring.' : 'Explore further'}
            </button>}
          </div>
          {!canExpand && viewed.expansion === 'available' && <p>The Atlas generation limit for this document has been reached.</p>}
          {viewed.expansion === 'exhausted' && <p>No additional supported detail was found.</p>}
          {!!connected.length && <>
            <h4>Related provisions</h4>
            {connected.map(edge => {
              const other = byId.get(edge.source_id === viewed.id ? edge.target_id : edge.source_id);
              if (!other) return null;
              return <details className="atlas-crosslink" key={edge.id}>
                <summary>{edge.relationship} · {other.label}</summary>
                <button type="button" className="atlas-action" onClick={() => reveal(other)}>View {other.label}</button>
                <Evidence sources={edge.citations} document={document} />
              </details>;
            })}
          </>}
        </>} />
      <p className="atlas-coverage">
        Reviewed passages from {graph.coverage.selected_chunks} of {graph.coverage.total_chunks} indexed chunks
        {graph.coverage.total_pages > 0 &&
          ` across ${graph.coverage.selected_pages} of ${graph.coverage.total_pages} indexed pages`}.
        {' '}{graph.verification === 'partial'
          ? 'Some generated items could not be verified and were omitted.'
          : 'Atlas highlights selected topics. Explore a branch for more detail.'}
      </p>
      <AtlasTimeline graph={graph} document={document} />
      <AtlasResearch graph={graph} document={document} language={language} onChoose={node => {
        reveal(node);
        atlas.current?.querySelector('.atlas-canvas')?.scrollIntoView({ block: 'nearest' });
      }} />
    </>}
  </section>;
}
