import { useState } from 'react';
import { Check, Copy, LoaderCircle, Send } from 'lucide-react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { ChatResponse, Language } from '../api';
import { sourceId } from './SourcePanel';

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
  error: string | null;
  onAsk: (question: string) => Promise<boolean>;
}

const prompts = ['What are my main obligations?', 'What are the termination terms?', 'Are there any fees or penalties?'];

function Answer({ message }: { message: QaMessage }) {
  const [copied, setCopied] = useState(false);
  const response = message.response;
  const citations = response?.citations ?? {};
  const markdown = message.text.replace(/\[(S\d+)\](?!\()/g, (marker, id: string) =>
    Object.hasOwn(citations, id) ? `[${id}](#${sourceId(message.id, id)})` : marker
  );

  return (
    <div className="answer-card">
      <div className="answer-markdown">
        <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
          a: ({ node: _node, href, children, ...props }) => (
            <a href={href} {...props} onClick={event => {
              if (!href?.startsWith(`#source-${message.id}-`) || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
              const target = document.getElementById(href.slice(1));
              if (!target) return;
              event.preventDefault();
              target.focus();
              target.scrollIntoView({ block: 'nearest' });
            }}>{children}</a>
          ),
        }}>{markdown}</Markdown>
      </div>
      {response?.status === 'uncited' || response?.status === 'invalid_citations' ||
      Boolean(response?.validation?.invalid?.length) ? (
        <p className="mt-3 text-sm font-semibold text-amber-800 dark:text-amber-200">Some claims could not be verified against the sources.</p>
      ) : null}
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
  language, setLanguage, messages, isAsking, isUploading, error, onAsk,
}: AgreementQaProps) {
  const [question, setQuestion] = useState('');
  const busy = isAsking || isUploading;

  return (
    <section id="ask-question" className="panel chat-panel" aria-labelledby="chat-heading">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 id="chat-heading">Conversation</h2>
          <p className="mt-1 text-sm text-muted">Ask about the terms or follow up on an answer.</p>
        </div>
        <label className="flex flex-wrap items-center gap-2 text-sm font-semibold">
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
            : <Answer key={message.id} message={message} />)}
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
