import { ArrowUpRight, FileText, Link2, ScanText } from 'lucide-react';
import type { IndexedDocument } from '../api';
import type { QaMessage } from './AgreementQa';

export function sourceId(messageId: string, citationId: string) {
  return `source-${encodeURIComponent(messageId)}-${encodeURIComponent(citationId)}`;
}

export function safeWebUrl(value?: string) {
  try {
    const parsed = new URL(value ?? '');
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.href : null;
  } catch {
    return null;
  }
}

export function SourcePanel({ active, messages }: {
  active: (IndexedDocument & { pdfUrl: string }) | null;
  messages: QaMessage[];
}) {
  const citedAnswers = messages.filter(message => Object.keys(message.response?.citations ?? {}).length).reverse();
  const originalUrl = active?.pdfUrl || safeWebUrl(active?.source_url);
  const FileIcon = active?.pdfUrl ? FileText : Link2;

  return (
    <section className="panel chat-panel evidence-panel" aria-labelledby="evidence-heading">
      <h2 id="evidence-heading">Source &amp; evidence</h2>
      {active && (
        <div className="active-source">
          <span className="source-icon"><FileIcon size={19} aria-hidden="true" /></span>
          <div>
            <span className="text-muted">{active.pdfUrl ? 'PDF document' : 'Public webpage'}</span>
            <strong>{active.title || active.filename}</strong>
          </div>
          {originalUrl && <a href={originalUrl} target="_blank" rel="noopener noreferrer" className="source-open"
            aria-label={active.pdfUrl ? 'Open PDF in a new tab' : 'Open original webpage in a new tab'}>
            <ArrowUpRight size={17} aria-hidden="true" />
          </a>}
        </div>
      )}
      {citedAnswers.length ? (
        <div className="evidence-groups">
          {citedAnswers.map(message => {
            const question = messages[messages.indexOf(message) - 1]?.text;
            return (
              <div key={message.id}>
                <h3>{question ?? 'Answer sources'}</h3>
                <ul aria-label="Sources" className="evidence-list">
                  {Object.entries(message.response?.citations ?? {}).map(([id, citation]) => {
                    const web = citation.source_type === 'web';
                    const webUrl = web ? safeWebUrl(citation.source_url) : null;
                    const uploaded = !!active?.pdfUrl && citation.document_id === active.document_id;
                    const label = web
                      ? (webUrl ? `${citation.title || webUrl} · ${webUrl}` : citation.title || 'Source unavailable')
                      : `${uploaded ? active.filename : citation.source} · page ${citation.page ?? 'unavailable'}`;
                    const href = web ? webUrl : uploaded && citation.page ? `${active.pdfUrl}#page=${citation.page}` : null;
                    return (
                      <li key={id} id={sourceId(message.id, id)} tabIndex={-1} className="source-row">
                        <span className="citation-label">{id}</span>
                        <div>
                          {href ? (
                            <a href={href} target="_blank" rel="noopener noreferrer">
                              {label} <ArrowUpRight size={13} aria-hidden="true" />
                            </a>
                          ) : <span>{label}</span>}
                          {citation.heading && <p>{citation.heading}</p>}
                          {citation.excerpt && <p className="text-muted">{citation.excerpt}</p>}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="empty-state">
          <ScanText size={24} aria-hidden="true" />
          <strong>No citations yet</strong>
          <p>{active ? 'Citations from your answers will appear here.' : 'Add a source to see its details and citations here.'}</p>
        </div>
      )}
    </section>
  );
}
