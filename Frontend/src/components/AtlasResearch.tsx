import { useRef, useState } from 'react';
import { ArrowUpRight, Compass, LoaderCircle } from 'lucide-react';
import { requestAtlasResearch, type IndexedDocument, type Language } from '../api';
import type { AtlasGraph, AtlasNode, ResearchResult } from '../atlas';
import { safeWebUrl } from './SourcePanel';

const topics = [
  ['tenancy', 'Tenancy and deposits'],
  ['employment', 'Employment protections'],
  ['notice', 'Notices and deadlines'],
  ['finance', 'Payments and fees'],
  ['privacy', 'Privacy and records'],
  ['appeals', 'Appeals and dispute resolution'],
  ['compliance', 'Regulatory duties and penalties'],
] as const;

const jurisdictions = [
  ['india', 'India'], ['odisha', 'Odisha, India'], ['delhi', 'Delhi, India'],
  ['maharashtra', 'Maharashtra, India'], ['tamil-nadu', 'Tamil Nadu, India'], ['karnataka', 'Karnataka, India'],
] as const;

const stop = new Set(['about', 'under', 'rules', 'legal', 'where', 'rights', 'requirements', 'public', 'india', 'government']);
function words(text: string) {
  return [...text.toLowerCase().matchAll(/\p{L}{4,}/gu)].map(([word]) => word.replace(/s$/, '')).filter(word => !stop.has(word));
}

function suggestNodes(graph: AtlasGraph, research: ResearchResult) {
  const ideas = new Set(words(research.ideas.join(' ')));
  const topic = new Set(words(research.topic));
  return graph.nodes.filter(node => node.id !== graph.root_id).map(node => {
    const name = new Set(words(node.label));
    const description = new Set(words(node.description));
    let score = 0;
    for (const word of new Set([...ideas, ...topic])) {
      if (name.has(word)) score += ideas.has(word) ? 4 : 2;
      else if (description.has(word)) score += 1;
    }
    return { node, score };
  }).filter(({ score }) => score > 0)
    .sort((a, b) => b.score - a.score).slice(0, 3).map(({ node }) => node);
}

export function AtlasResearch({ document, language, graph, onChoose }: {
  document: IndexedDocument;
  language: Language;
  graph: AtlasGraph;
  onChoose: (node: AtlasNode) => void;
}) {
  const [topic, setTopic] = useState('');
  const [jurisdiction, setJurisdiction] = useState('india');
  const [result, setResult] = useState<ResearchResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const running = useRef(false);
  const topicLabel = topics.find(item => item[0] === topic)?.[1];
  const jurisdictionLabel = jurisdictions.find(item => item[0] === jurisdiction)?.[1];
  const matches = result ? suggestNodes(graph, result) : [];

  async function search() {
    if (!topicLabel || !jurisdictionLabel || running.current) return;
    running.current = true;
    setBusy(true);
    setError('');
    try {
      setResult(await requestAtlasResearch(document, language, topic, jurisdiction));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Public research is unavailable.');
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return <details className="atlas-research">
    <summary><Compass size={18} /> Explore beyond this document</summary>
    <p>Search public sources for ideas about which existing Atlas topics to open. Public findings don’t determine which rules apply to this document.</p>
    <div className="atlas-research-form">
      <label>Public topic
        <select className="field" value={topic} disabled={busy} onChange={event => { setTopic(event.target.value); setResult(null); setError(''); }}>
          <option value="">Choose a topic</option>
          {topics.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <label>Jurisdiction
        <select className="field" value={jurisdiction} disabled={busy} onChange={event => { setJurisdiction(event.target.value); setResult(null); setError(''); }}>
          {jurisdictions.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
    </div>
    {topicLabel && <p aria-live="polite">Sent to Olostep when you search: <strong>{topicLabel}</strong> · <strong>{jurisdictionLabel}</strong></p>}
    <button type="button" className="atlas-action" disabled={!topicLabel || busy} onClick={() => void search()}>
      {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden="true" />}
      {busy ? 'Searching public sources…' : 'Search public sources'}
    </button>
    {error && <p role="alert" className="feedback-error">{error}</p>}
    {result && <div className="atlas-research-results" aria-live="polite">
      {!!result.ideas.length && <p><strong>Topics found on the web</strong> · {result.ideas.join(' · ')}</p>}
      <h4>Public web sources</h4>
      <ul>{result.sources.map(source => {
        const href = safeWebUrl(source);
        return href && <li key={href}><a href={href} target="_blank" rel="noopener noreferrer">
          {href} <ArrowUpRight size={13} />
        </a></li>;
      })}</ul>
      <h4>Suggested existing Atlas nodes</h4>
      {matches.length ? <div className="atlas-inspector-actions">{matches.map(node =>
        <button type="button" className="atlas-action" key={node.id} onClick={() => onChoose(node)}>
          {node.label}
        </button>)}</div> : <p>No generated Atlas nodes matched these public search topics.</p>}
    </div>}
  </details>;
}
