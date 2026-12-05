import { useEffect, useRef, useState } from 'react';
import { ArrowDown, BookOpen, Moon, Sun } from 'lucide-react';
import { askQuestion, uploadPdf, uploadUrl, type IndexedDocument, type Language } from './api';
import { AgreementQa, type QaMessage } from './components/AgreementQa';
import { AppBackground } from './components/AppBackground';
import { UploadPortal } from './components/UploadPortal';
import hero from './assets/agreement-desk.jpg';

export default function App() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));
  const [active, setActive] = useState<(IndexedDocument & { pdfUrl: string }) | null>(null);
  const [mode, setMode] = useState<'pdf' | 'link'>('pdf');
  const [url, setUrl] = useState('');
  const [draft, setDraft] = useState(false);
  const [language, setLanguage] = useState<Language>('English');
  const [messages, setMessages] = useState<QaMessage[]>([]);
  const [busy, setBusy] = useState<'upload' | 'chat' | null>(null);
  const inFlight = useRef(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    try {
      localStorage.setItem('clearclause-theme', dark ? 'dark' : 'light');
    } catch {}
  }, [dark]);

  useEffect(() => () => {
    if (active) URL.revokeObjectURL(active.pdfUrl);
  }, [active]);

  async function handleUpload(file: File) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy('upload');
    setUploadError(null);
    try {
      const indexed = await uploadPdf(file);
      const pdfUrl = URL.createObjectURL(new Blob([file], { type: 'application/pdf' }));
      setActive({ ...indexed, pdfUrl });
      setMessages([]);
      setChatError(null);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : 'The PDF could not be uploaded.');
    } finally {
      setBusy(null);
      inFlight.current = false;
    }
  }

  function switchMode(next: 'pdf' | 'link') {
    if (next === mode || inFlight.current) return;
    if ((active || draft || url) && !window.confirm('Switch source type? This clears the selected source and chat.')) return;
    setActive(null); setMessages([]); setUrl(''); setDraft(false);
    setUploadError(null); setChatError(null); setMode(next);
  }

  async function handleLink() {
    if (inFlight.current) return;
    inFlight.current = true; setBusy('upload'); setUploadError(null);
    try {
      const indexed = await uploadUrl(url.trim());
      setActive({ ...indexed, pdfUrl: '' }); setMessages([]); setChatError(null);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : 'The webpage could not be imported.');
    } finally { setBusy(null); inFlight.current = false; }
  }

  async function handleAsk(question: string) {
    if (!active || inFlight.current) return false;
    inFlight.current = true;
    setBusy('chat');
    setChatError(null);
    const userMessage: QaMessage = { id: String(messages.length + 1), role: 'user', text: question };
    setMessages((previous) => [...previous, userMessage]);

    try {
      const response = await askQuestion(active, question, language);
      setMessages((previous) => [...previous, {
        id: response.message_id ?? String(previous.length + 1),
        role: 'assistant',
        text: response.answer,
        response,
      }]);
      return true;
    } catch (error) {
      setMessages((previous) => previous.filter(({ id }) => id !== userMessage.id));
      setChatError(error instanceof Error ? error.message : 'The question could not be answered.');
      return false;
    } finally {
      setBusy(null);
      inFlight.current = false;
    }
  }

  return (
    <>
      <AppBackground />
      <header className="site-header">
        <div className="layout flex min-h-17 items-center justify-between gap-5">
          <a href="#top" className="brand" aria-label="ClearClause home">
            <span className="brand-mark"><BookOpen size={19} aria-hidden="true" /></span>
            ClearClause
          </a>
          <nav aria-label="Primary" className="flex items-center gap-4 sm:gap-6">
            <a href="#upload" className="text-sm font-semibold hover:underline underline-offset-4">Upload</a>
            {active && <a href="#ask-question" className="text-sm font-semibold hover:underline underline-offset-4">Chat</a>}
            <button type="button" className="theme-button" onClick={() => setDark(!dark)}
              aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}>
              {dark ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
            </button>
          </nav>
        </div>
      </header>
      <main id="top" className="layout pb-16 pt-8 sm:pt-12">
        <section className="hero" aria-labelledby="home-heading">
          <div className="hero-copy">
            <h1 id="home-heading" className="font-display text-5xl font-bold leading-[0.98] tracking-tight sm:text-6xl">
              Understand your agreement.
            </h1>
            <p className="mt-5 max-w-md text-base leading-relaxed text-muted">
              Upload a PDF or import a public webpage, ask about its terms, and check the supporting sources.
            </p>
            <a href="#upload" className="primary-button mt-7 self-start">
              Go to upload <ArrowDown size={17} aria-hidden="true" />
            </a>
          </div>
          <img src={hero} alt="" className="hero-image" />
        </section>
        <div className="mt-6 grid gap-6">
          <div className="flex gap-3" aria-label="Source type">
            <button className="primary-button" aria-pressed={mode === 'pdf'} disabled={!!busy} onClick={() => switchMode('pdf')}>Upload PDF</button>
            <button className="primary-button" aria-pressed={mode === 'link'} disabled={!!busy} onClick={() => switchMode('link')}>Paste a Link</button>
          </div>
          {mode === 'link' ? <section id="upload" className="panel p-5 sm:p-7">
            <h2 className="font-display text-2xl font-bold">Import a public webpage</h2>
            <p className="my-3 text-sm text-muted">One allowed HTTPS webpage. No private, signed or PDF links.</p>
            <form onSubmit={event => { event.preventDefault(); void handleLink(); }}>
              <label htmlFor="source-url">Webpage URL</label>
              <input id="source-url" className="field w-full p-3 my-3" type="url" required maxLength={2048} value={url}
                disabled={!!busy} placeholder="https://www.rbi.org.in/" onChange={event => setUrl(event.target.value)} />
              <button className="primary-button" disabled={!!busy || !url.trim()}>{busy === 'upload' ? 'Importing webpage…' : 'Import webpage'}</button>
            </form>
            {uploadError && <p role="alert" className="feedback-error mt-3">{uploadError}</p>}
            <p role="status" className="mt-3">{busy === 'upload' ? 'Preparing webpage for questions.' : active ? `${active.title} is ready for questions.` : ''}</p>
          </section> : <UploadPortal document={active} isUploading={busy === 'upload'} isAsking={busy === 'chat'}
            error={uploadError} onUpload={handleUpload} onDraft={setDraft} />}
          {active && (
            <AgreementQa key={active.conversation_id} language={language} setLanguage={setLanguage}
              messages={messages} isAsking={busy === 'chat'} isUploading={busy === 'upload'}
              documentId={active.document_id} pdfUrl={active.pdfUrl} filename={active.filename}
              error={chatError} onAsk={handleAsk} />
          )}
        </div>
      </main>
    </>
  );
}
