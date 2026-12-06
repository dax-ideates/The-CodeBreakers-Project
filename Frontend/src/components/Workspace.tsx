import { useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, FileText, Link2, LoaderCircle, MessageSquareText } from 'lucide-react';
import { askQuestion, uploadPdf, uploadUrl, type IndexedDocument, type Language } from '../api';
import { AgreementQa, type QaMessage } from './AgreementQa';
import { SourcePanel } from './SourcePanel';
import { UploadPortal } from './UploadPortal';

type SourceMode = 'pdf' | 'link';

const sourceModes = [
  { mode: 'pdf', icon: FileText, title: 'Got a PDF? Gotcha.', action: 'Choose a PDF' },
  { mode: 'link', icon: Link2, title: 'Have the document link? No probs.', action: 'Use a webpage' },
] as const;

export function Workspace() {
  const [active, setActive] = useState<(IndexedDocument & { pdfUrl: string }) | null>(null);
  const [mode, setMode] = useState<SourceMode>('pdf');
  const [stage, setStage] = useState('Sending PDF…');
  const [url, setUrl] = useState('');
  const [draft, setDraft] = useState(false);
  const [language, setLanguage] = useState<Language>('English');
  const [messages, setMessages] = useState<QaMessage[]>([]);
  const [busy, setBusy] = useState<'upload' | 'chat' | null>(null);
  const inFlight = useRef(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);
  const urlHint = useId();

  useEffect(() => {
    if (!active?.pdfUrl) return;
    const pdfUrl = active.pdfUrl;
    return () => URL.revokeObjectURL(pdfUrl);
  }, [active]);

  function switchMode(next: SourceMode) {
    if (next === mode || inFlight.current) return;
    if ((active || draft || url) && !window.confirm('Switch source type? This clears the selected source and chat.')) return;
    setActive(null);
    setMessages([]);
    setUrl('');
    setDraft(false);
    setUploadError(null);
    setChatError(null);
    setMode(next);
  }

  async function handleUpload(source: File | string) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy('upload');
    setStage('Sending PDF…');
    setUploadError(null);
    const isLink = typeof source === 'string';
    try {
      const indexed = isLink ? await uploadUrl(source) : await uploadPdf(source, setStage);
      const pdfUrl = isLink ? '' : URL.createObjectURL(new Blob([source], { type: 'application/pdf' }));
      setActive({ ...indexed, pdfUrl });
      setMessages([]);
      setChatError(null);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message :
        isLink ? 'The webpage could not be imported.' : 'The PDF could not be uploaded.');
    } finally {
      setBusy(null);
      inFlight.current = false;
    }
  }

  async function handleAsk(question: string) {
    if (!active || inFlight.current) return false;
    inFlight.current = true;
    setBusy('chat');
    setChatError(null);
    const userMessage: QaMessage = { id: `question-${messages.length}`, role: 'user', text: question };
    setMessages(previous => [...previous, userMessage]);

    try {
      const response = await askQuestion(active, question, language);
      setMessages(previous => [...previous, {
        id: `answer-${previous.length}`,
        role: 'assistant',
        text: response.answer,
        response,
      }]);
      return true;
    } catch (error) {
      setMessages(previous => previous.filter(({ id }) => id !== userMessage.id));
      setChatError(error instanceof Error ? error.message : 'The question could not be answered.');
      return false;
    } finally {
      setBusy(null);
      inFlight.current = false;
    }
  }

  return (
    <div className="layout workspace">
      <section className="workspace-heading" aria-labelledby="workspace-heading">
        <h1 id="workspace-heading">Review an agreement</h1>
        <p>Choose a source, ask about its terms, and read the evidence alongside the conversation.</p>
      </section>
      <div className="mode-grid" role="group" aria-label="Source type">
        {sourceModes.map(({ mode: value, icon: Icon, title, action }) => (
          <button type="button" className={`mode-card mode-${value}`} key={value}
            aria-pressed={mode === value} aria-controls="upload" disabled={!!busy} onClick={() => switchMode(value)}>
            <span className="mode-content">
              <strong>{title}</strong>
              <span className="mode-action">{action} <ArrowRight size={15} aria-hidden="true" /></span>
            </span>
            <span className="mode-art" aria-hidden="true"><Icon size={26} /></span>
          </button>
        ))}
      </div>
      {mode === 'pdf' ? (
        <UploadPortal stage={stage} document={active} isUploading={busy === 'upload'} isAsking={busy === 'chat'}
          error={uploadError} onUpload={handleUpload} onDraft={setDraft} />
      ) : (
        <section id="upload" className="panel intake-panel" aria-labelledby="link-heading">
          <div>
            <h2 id="link-heading">Import a public webpage</h2>
            <p id={urlHint} className="text-muted mt-1 text-sm">Use an HTTPS link from a supported site.</p>
          </div>
          <form className="mt-4" onSubmit={event => { event.preventDefault(); void handleUpload(url.trim()); }}>
            <label htmlFor="source-url" className="text-sm font-semibold">Webpage URL</label>
            <div className="intake-form-row">
              <input id="source-url" className="field min-w-0 px-4 py-3" type="url" required maxLength={2048}
                aria-describedby={urlHint} value={url} disabled={!!busy} placeholder="https://www.rbi.org.in/"
                onChange={event => setUrl(event.target.value)} />
              <button className="primary-button" disabled={!!busy || !url.trim()}>
                {busy === 'upload' && <LoaderCircle className="animate-spin" size={17} aria-hidden="true" />}
                {busy === 'upload' ? 'Importing webpage…' : 'Import webpage'}
              </button>
            </div>
          </form>
          {uploadError && <p role="alert" className="feedback-error mt-3">{uploadError}</p>}
          <p role="status" className="intake-status text-sm text-muted">
            {busy === 'upload' ? 'Preparing your webpage for questions.' : active ? `${active.title} is ready for questions.` : ''}
          </p>
        </section>
      )}
      {active?.timeline && <section className="panel intake-panel" aria-label="Document dates">
        <h2>Document dates</h2>
        <p className="text-sm text-muted">Scanned {active.timeline.pages} extracted text pages for complete English month-name, ISO and numeric dates. Relative deadlines are excluded.</p>
        {active.timeline.skipped_pages && <p className="text-sm text-muted">
          Some PDF pages could not be read and are excluded from chat and the timeline.
          {' '}Skipped pages: {Object.keys(active.timeline.skipped_pages).join(', ')}.
        </p>}
        {active.timeline.events.length === 0 && <p>No matching dates found.</p>}
        {[true, false].map(ordered => {
          const events = active.timeline!.events.filter(event => Boolean(event.date) === ordered);
          if (!events.length) return null;
          return <div key={String(ordered)}>
            <h3>{ordered ? 'Earliest to latest' : 'Ambiguous numeric dates · document order'}</h3>
            <ol className="date-track" tabIndex={0} aria-label={ordered ? 'Chronological dates' : 'Ambiguous dates'}>
              {events.map((event, index) => <li key={index}>
                <strong>{event.text}</strong>
                {/\bamend(?:ed|ment|ments|s)?\b/i.test(event.excerpt) ? (
                  <aside className="my-2 border-l-2 p-2" aria-label="Amendment evidence">
                    <blockquote>{event.excerpt}</blockquote>
                    {/^(?:amended|amendment)(?:\s+(?:on|dated))?\s*$/i.test(event.excerpt.split(event.text)[0].trim()) &&
                      /^[.\s]*$/.test(event.excerpt.split(event.text)[1] ?? '') &&
                      <p>This passage gives the amendment date without describing the change.</p>}
                  </aside>
                ) : <blockquote>{event.excerpt}</blockquote>}
                <a className="underline" href={active.pdfUrl + '#page=' + event.page} target="_blank" rel="noreferrer">Page {event.page}</a>
              </li>)}
            </ol>
          </div>;
        })}
      </section>}
      <div className="workspace-grid">
        {active ? (
          <AgreementQa key={active.conversation_id} language={language} setLanguage={setLanguage}
            messages={messages} isAsking={busy === 'chat'} isUploading={busy === 'upload'}
            error={chatError} onAsk={handleAsk} />
        ) : (
          <section className="panel chat-panel" aria-labelledby="chat-heading">
            <h2 id="chat-heading">Conversation</h2>
            <div className="empty-state">
              <MessageSquareText size={24} aria-hidden="true" />
              <strong>Your conversation starts here</strong>
              <p>Add a source above to ask your first question.</p>
            </div>
          </section>
        )}
        <SourcePanel active={active} messages={messages} />
      </div>
    </div>
  );
}
