import { useState } from 'react';
import { Check, Copy, LoaderCircle, Send } from 'lucide-react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { ChatResponse, Language } from '../api';

export interface QaMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  response?: ChatResponse;
}

interface AgreementQaProps {
  language: Language;
  setLanguage: (language: Language) => void;
  messages: QaMessage[];
  isAsking: boolean;
  isUploading: boolean;
  documentId: string;
  pdfUrl: string;
  filename: string;
  error: string | null;
  onAsk: (question: string) => Promise<boolean>;
}

const prompts = ['What are my main obligations?', 'What are the termination terms?', 'Are there any fees or penalties?'];

interface SourceDocument {
  documentId: string;
  pdfUrl: string;
  filename: string;
}

function Answer({ message, documentId, pdfUrl, filename }: SourceDocument & { message: QaMessage }) {
  const [copied, setCopied] = useState(false);
  const response = message.response;
  const citations = Object.entries(response?.citations ?? {});
  const prefix = 'source-' + encodeURIComponent(message.id);
  const markdown = message.text.replace(/\[(S\d+)\](?!\()/g, (marker, id: string) =>
    Object.hasOwn(response?.citations ?? {}, id) ? `[${id}](#${prefix}-${id})` : marker
  );

  return (
    <div className="answer-card">
      <div className="answer-markdown"><Markdown remarkPlugins={[remarkGfm]} skipHtml>{markdown}</Markdown></div>
      {response?.status === 'uncited' || response?.status === 'invalid_citations' ||
      Boolean(response?.validation?.invalid?.length) ? (
        <p className="mt-3 text-sm font-semibold text-amber-800 dark:text-amber-200">Some claims could not be verified against the sources.</p>
      ) : null}
      {citations.length > 0 && (
        <ul aria-label="Sources" className="mt-3 grid gap-2 border-t border-current/10 pt-3">
          {citations.map(([id, citation]) => {
            let webUrl: string | null = null;
            try {
              const parsed = new URL(citation.source_url ?? '');
              if (citation.source_type === 'web' && parsed.protocol === 'https:' && !parsed.username && !parsed.password) webUrl = parsed.href;
            } catch {}
            const uploaded = !!pdfUrl && citation.document_id === documentId;
            if (citation.source_type === 'web') return (
              <li key={id} id={`${prefix}-${id}`} tabIndex={-1} className="source-row">
                <span className="font-mono text-xs font-semibold">{id}</span>
                <div>{webUrl ? <a href={webUrl} target="_blank" rel="noopener noreferrer" className="break-all underline">{citation.title || webUrl} · {webUrl}</a> : <span>Source unavailable</span>}
                  {citation.heading && <p>{citation.heading}</p>}
                  {citation.excerpt && <p className="text-sm text-muted">{citation.excerpt}</p>}
                </div>
              </li>
            );
            const label = `${uploaded ? filename : citation.source} · page ${citation.page}`;
            return (
              <li key={id} id={`${prefix}-${id}`} tabIndex={-1} className="source-row">
                <span className="font-mono text-xs font-semibold">{id}</span>
                {uploaded ? (
                  <a href={`${pdfUrl}#page=${citation.page}`} target="_blank" rel="noopener noreferrer" className="break-all underline">{label}</a>
                ) : <span className="break-all">{label}</span>}
              </li>
            );
          })}
        </ul>
      )}
      {response?.history_saved === false && (
        <p className="mt-3 text-sm text-muted">This turn may be missing from the context of follow-up questions.</p>
      )}
      <button type="button" className="mt-3 inline-flex items-center gap-2 text-xs font-semibold underline-offset-4 hover:underline"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(message.text);
            setCopied(true);
          } catch {
            setCopied(false);
          }
        }}>
        {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
        {copied ? 'Copied' : 'Copy answer'}
      </button>
    </div>
  );
}

export function AgreementQa({
  language, setLanguage, messages, isAsking, isUploading, error, onAsk, documentId, pdfUrl, filename,
}: AgreementQaProps) {
  const [question, setQuestion] = useState('');
  const busy = isAsking || isUploading;

  return (
    <section id="ask-question" className="panel p-5 sm:p-7" aria-labelledby="chat-heading">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 id="chat-heading" className="font-display text-2xl font-bold">Ask about your agreement</h2>
          <p className="mt-1 text-sm text-muted">Follow up in the same chat to ask for more detail.</p>
        </div>
        <label className="flex items-center gap-2 text-sm font-semibold">
          Answer language
          <select value={language} disabled={busy} className="field px-3 py-2" onChange={(event) => setLanguage(event.target.value as Language)}>
            <option value="English">English</option>
            <option value="Hindi">हिन्दी</option>
            <option value="Marathi">मराठी</option>
          </select>
        </label>
      </div>

      {messages.length === 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {prompts.map((prompt) => (
            <button key={prompt} type="button" className="prompt-button" disabled={busy}
              onClick={async () => {
                setQuestion(prompt);
                if (await onAsk(prompt)) setQuestion('');
              }}>{prompt}</button>
          ))}
        </div>
      )}

      {messages.length > 0 && (
        <div role="log" aria-label="Conversation" className="mt-5 space-y-3">
          {messages.map((message) => message.role === 'user'
            ? <p key={message.id} className="user-message">{message.text}</p>
            : <Answer key={message.id} message={message} documentId={documentId} pdfUrl={pdfUrl} filename={filename} />)}
        </div>
      )}
      {error && <p className="feedback-error mt-3" role="alert">{error}</p>}
      {isAsking && <p className="mt-3 flex items-center gap-2 text-sm text-muted" role="status">
        <LoaderCircle className="animate-spin" size={16} aria-hidden="true" /> Reading your agreement…
      </p>}
      <form className="mt-5 flex flex-col gap-3 sm:flex-row" onSubmit={async (event) => {
        event.preventDefault();
        const trimmed = question.trim();
        if (!busy && trimmed && await onAsk(trimmed)) setQuestion('');
      }}>
        <label className="sr-only" htmlFor="question">Your question</label>
        <input id="question" className="field min-w-0 flex-1 px-4 py-3" value={question} maxLength={2000}
          placeholder="What does my agreement say about…?" disabled={busy}
          onChange={(event) => setQuestion(event.target.value)} />
        <button type="submit" className="primary-button" disabled={busy || !question.trim()}>
          Ask question <Send size={16} aria-hidden="true" />
        </button>
      </form>
    </section>
  );
}
