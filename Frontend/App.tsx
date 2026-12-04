import { useEffect, useState } from 'react';
import { AlertCircle, ShieldOff, RefreshCw, History, Sun, Moon, ArrowLeft } from 'lucide-react';
import { AppBackground } from './components/AppBackground';
import { Header } from './components/Header';
import { GetStartedPage, type ThemeMode } from './components/GetStartedPage';
import { UploadPortal, type InputMode } from './components/UploadPortal';
import { AnalysisView } from './components/AnalysisView';
import { InsuranceView } from './components/InsuranceView';
import { AgreementQa } from './components/AgreementQa';
import { LANGUAGE_OPTIONS, UI_COPY } from './i18n';
import type { DocumentAnalysisResult, QaMessage, SupportedLanguage } from './types';

interface SessionEntry {
  id: string;
  label: string;
  cache: Partial<Record<SupportedLanguage, DocumentAnalysisResult>>;
  activeLang: SupportedLanguage;
}

function AnalysisSkeleton() {
  return (
    <div className="space-y-6 animate-pulse" aria-hidden="true">
      <div className="bg-white/90 dark:bg-[#0c222c]/88 backdrop-blur-sm border border-stone-200/90 dark:border-teal-200/15 rounded-xl p-6 sm:p-8 space-y-4">
        <div className="h-3 w-72 bg-stone-200 dark:bg-teal-950/80 rounded" />
        <div className="h-7 w-2/3 bg-stone-200 dark:bg-teal-950/80 rounded" />
        <div className="space-y-2 pt-2">
          <div className="h-4 w-full bg-stone-100 dark:bg-teal-950/50 rounded" />
          <div className="h-4 w-5/6 bg-stone-100 dark:bg-teal-950/50 rounded" />
          <div className="h-4 w-4/6 bg-stone-100 dark:bg-teal-950/50 rounded" />
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-6 border-t border-stone-200/80 dark:border-teal-200/12">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="p-4 bg-stone-50/90 dark:bg-[#081922]/75 rounded-lg space-y-2">
              <div className="h-3 w-20 bg-stone-200 dark:bg-teal-950/80 rounded" />
              <div className="h-5 w-28 bg-stone-200 dark:bg-teal-950/80 rounded" />
            </div>
          ))}
        </div>
      </div>

      {[1, 2, 3].map((n) => (
        <div key={n} className="bg-white/90 dark:bg-[#0c222c]/88 backdrop-blur-sm border border-stone-200/90 dark:border-teal-200/15 rounded-xl p-6 space-y-4">
          <div className="flex justify-between">
            <div className="h-5 w-1/3 bg-stone-200 dark:bg-teal-950/80 rounded" />
            <div className="h-4 w-28 bg-stone-100 dark:bg-teal-950/50 rounded" />
          </div>
          <div className="h-4 w-full bg-stone-100 dark:bg-teal-950/50 rounded" />
          <div className="h-4 w-3/4 bg-stone-100 dark:bg-teal-950/50 rounded" />
        </div>
      ))}
    </div>
  );
}

function getInitialTheme(): ThemeMode {
  try {
    return localStorage.getItem('kirayasetu-theme') === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

export default function App() {
  const [hasEnteredWorkspace, setHasEnteredWorkspace] = useState(false);
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);
  const [language, setLanguage] = useState<SupportedLanguage>('en');
  const [inputMode, setInputMode] = useState<InputMode>('file');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [documentUrl, setDocumentUrl] = useState('');
  const [pastedText, setPastedText] = useState('');
  const [isPortalExpanded, setIsPortalExpanded] = useState(true);

  useEffect(() => {
    const isDark = theme === 'dark';
    document.documentElement.classList.toggle('dark', isDark);
    document.documentElement.style.colorScheme = theme;
    try {
      localStorage.setItem('kirayasetu-theme', theme);
    } catch {
      // Storage unavailable
    }
  }, [theme]);

  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analysisCache, setAnalysisCache] = useState<
    Partial<Record<SupportedLanguage, DocumentAnalysisResult>>
  >({});
  const [activeAnalysisLang, setActiveAnalysisLang] = useState<SupportedLanguage | null>(null);
  const [sessionHistory, setSessionHistory] = useState<SessionEntry[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [qaMessages, setQaMessages] = useState<QaMessage[]>([]);
  const [isAsking, setIsAsking] = useState(false);
  const [qaError, setQaError] = useState<string | null>(null);

  const copy = UI_COPY[language];
  const analysis =
    analysisCache[language] ?? (activeAnalysisLang ? analysisCache[activeAnalysisLang] ?? null : null);

  const parseJsonResponse = async (response: Response) => {
    const raw = await response.text();
    try {
      return JSON.parse(raw);
    } catch {
      if (!response.ok) {
        throw new Error(
          `Server returned status ${response.status}. The analysis service may be restarting or busy—please try again.`
        );
      }
      throw new Error('Received an unexpected non-JSON response from the server. Please try again.');
    }
  };

  const handleAnalyze = async (overrideLang?: SupportedLanguage) => {
    const targetLang = overrideLang ?? language;
    setErrorMessage(null);
    setIsAnalyzing(true);
    setQaError(null);

    try {
      let response: Response;

      if (inputMode === 'file' && selectedFile) {
        const formData = new FormData();
        formData.append('file', selectedFile);
        formData.append('outputLanguage', targetLang);
        response = await fetch('/api/analyze', {
          method: 'POST',
          body: formData,
        });
      } else if (inputMode === 'url') {
        response = await fetch('/api/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            documentUrl: documentUrl.trim(),
            outputLanguage: targetLang,
          }),
        });
      } else {
        response = await fetch('/api/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            text: pastedText,
            outputLanguage: targetLang,
          }),
        });
      }

      const data = await parseJsonResponse(response);
      if (!response.ok) {
        throw new Error(data?.error || 'Analysis failed.');
      }

      const result = data as DocumentAnalysisResult;
      const newCache = { [targetLang]: result };
      setAnalysisCache(newCache);
      setActiveAnalysisLang(targetLang);
      setQaMessages([]);

      if (result.documentKind !== 'unsupported') {
        const entryId = `doc-${Date.now()}`;
        const label = selectedFile?.name || result.documentTitle;
        setActiveSessionId(entryId);
        setSessionHistory((prev) =>
          [{ id: entryId, label, cache: newCache, activeLang: targetLang }, ...prev].slice(0, 5)
        );
        setIsPortalExpanded(false);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Unable to analyze document.');
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleTranslateExisting = async (targetLang: SupportedLanguage) => {
    if (analysisCache[targetLang]) {
      setActiveAnalysisLang(targetLang);
      return;
    }
    const sourceAnalysis = analysis;
    if (!sourceAnalysis) return;

    setErrorMessage(null);
    setIsAnalyzing(true);

    try {
      const response = await fetch('/api/translate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          analysis: sourceAnalysis,
          targetLanguage: targetLang,
        }),
      });

      const data = await parseJsonResponse(response);
      if (!response.ok) {
        throw new Error(data?.error || 'Translation failed.');
      }

      const translated = data as DocumentAnalysisResult;
      const updatedCache = { ...analysisCache, [targetLang]: translated };
      setAnalysisCache(updatedCache);
      setActiveAnalysisLang(targetLang);
      if (activeSessionId) {
        setSessionHistory((prev) =>
          prev.map((item) =>
            item.id === activeSessionId
              ? { ...item, cache: updatedCache, activeLang: targetLang }
              : item
          )
        );
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Unable to translate summary.');
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleLanguageChange = (nextLang: SupportedLanguage) => {
    setLanguage(nextLang);
    if (analysisCache[nextLang]) {
      setActiveAnalysisLang(nextLang);
    }
  };

  const handleSelectSessionEntry = (entry: SessionEntry) => {
    setAnalysisCache(entry.cache);
    const preferredLang = entry.cache[language] ? language : entry.activeLang;
    setActiveAnalysisLang(preferredLang);
    setActiveSessionId(entry.id);
    setQaMessages([]);
    setErrorMessage(null);
    setIsPortalExpanded(false);
  };

  const handleLoadSample = (text: string, sampleLang: SupportedLanguage) => {
    setInputMode('text');
    setSelectedFile(null);
    setPastedText(text);
    setErrorMessage(null);
    setLanguage(sampleLang);
    setIsPortalExpanded(true);
  };

  const handleEnterWorkspace = () => {
    setHasEnteredWorkspace(true);
    setIsPortalExpanded(true);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleGoHome = () => {
    setHasEnteredWorkspace(false);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleStartWithSample = (text: string, sampleLang: SupportedLanguage) => {
    handleLoadSample(text, sampleLang);
    setHasEnteredWorkspace(true);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleReset = () => {
    setHasEnteredWorkspace(true);
    setSelectedFile(null);
    setDocumentUrl('');
    setPastedText('');
    setAnalysisCache({});
    setActiveAnalysisLang(null);
    setActiveSessionId(null);
    setErrorMessage(null);
    setQaMessages([]);
    setQaError(null);
    setIsPortalExpanded(true);
    const portal = document.getElementById('upload-portal');
    portal?.scrollIntoView({ behavior: 'smooth' });
  };

  const handleAskQuestion = async (questionText: string) => {
    if (!analysis || analysis.documentKind === 'unsupported') return;

    const userMsg: QaMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: questionText,
      language,
    };

    setQaMessages((prev) => [...prev, userMsg]);
    setIsAsking(true);
    setQaError(null);

    try {
      const compactContext =
        analysis.documentKind === 'rental' || analysis.documentKind === 'employment'
          ? JSON.stringify({
              documentKind: analysis.documentKind,
              documentTitle: analysis.documentTitle,
              documentSubType: analysis.documentSubType,
              jurisdictionContext: analysis.jurisdictionContext,
              plainLanguageSummary: analysis.plainLanguageSummary,
              keyTerms: analysis.keyTerms,
              clauses: analysis.clauses.map((c) => ({
                clauseNumber: c.clauseNumber,
                title: c.title,
                ruleReference: c.ruleReference,
                originalExcerpt: c.originalExcerpt,
                plainExplanation: c.plainExplanation,
                legalAlignment: c.legalAlignment,
                statutoryBenchmark: c.statutoryBenchmark,
                proposedReplacementClause: c.proposedReplacementClause,
              })),
              statutoryChecks: analysis.statutoryChecks,
            })
          : JSON.stringify({
              documentKind: 'insurance',
              documentTitle: analysis.documentTitle,
              documentSubType: analysis.documentSubType,
              jurisdictionContext: analysis.jurisdictionContext,
              plainLanguageSummary: analysis.plainLanguageSummary,
              insuranceData: analysis.insuranceData,
            });

      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: questionText,
          outputLanguage: language,
          agreementContext: compactContext,
        }),
      });

      const data = await parseJsonResponse(response);
      if (!response.ok) {
        throw new Error(data?.error || 'Could not answer question.');
      }

      const assistantMsg: QaMessage = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: data.answer,
        language,
      };
      setQaMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setQaError(err instanceof Error ? err.message : 'Unable to process question.');
    } finally {
      setIsAsking(false);
    }
  };

  const needsTranslation = analysis !== null && !analysisCache[language] && !isAnalyzing;

  return (
    <div className="relative min-h-screen flex flex-col text-slate-900 dark:text-slate-100 transition-colors">
      <AppBackground />
      <Header
        copy={copy}
        mode={hasEnteredWorkspace ? 'workspace' : 'landing'}
        onGoHome={handleGoHome}
        onEnterWorkspace={handleEnterWorkspace}
        onNewAgreement={handleReset}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
        {!hasEnteredWorkspace ? (
          <GetStartedPage
            copy={copy}
            language={language}
            onLanguageChange={handleLanguageChange}
            theme={theme}
            onThemeChange={setTheme}
            onEnterWorkspace={handleEnterWorkspace}
            onStartWithSample={handleStartWithSample}
          />
        ) : (
          <>
            {/* Workspace Language, Theme & Scope Toolbar */}
            <div className="no-print flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4 pb-4 border-b border-stone-300/60 dark:border-teal-200/15">
              <div className="flex flex-wrap items-center gap-3 max-w-3xl">
                <button
                  type="button"
                  onClick={handleGoHome}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold text-slate-700 dark:text-slate-200 bg-white/80 dark:bg-[#0c222c]/85 hover:bg-white dark:hover:bg-[#133645] border border-stone-300/70 dark:border-teal-200/15 rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer"
                >
                  <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{copy.backToOverviewLabel}</span>
                </button>
                <p className="text-xs text-slate-600 dark:text-slate-300/90 leading-relaxed">
                  {copy.scopeNote}
                </p>
              </div>

          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-300 whitespace-nowrap">
              {copy.languageLabel}:
            </span>
            <div
              role="group"
              aria-label={copy.languageLabel}
              className="inline-flex items-center gap-1 p-1 bg-stone-200/75 dark:bg-[#091e27]/90 border border-stone-300/60 dark:border-teal-200/15 rounded-lg backdrop-blur-sm"
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <button
                  key={opt.code}
                  type="button"
                  onClick={() => handleLanguageChange(opt.code)}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors duration-150 whitespace-nowrap shrink-0 cursor-pointer ${
                    language === opt.code
                      ? 'bg-white dark:bg-[#133645] text-slate-900 dark:text-[#f5efe2] shadow-xs'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {opt.nativeLabel}
                </button>
              ))}
            </div>

            {needsTranslation && (
              <button
                type="button"
                onClick={() => handleTranslateExisting(language)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-[#0f3d4c] dark:text-[#e5cd9b] bg-white/85 dark:bg-[#0c222c]/90 hover:bg-white dark:hover:bg-[#133645] border border-stone-300/80 dark:border-teal-200/20 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{copy.reSummarizeButton}</span>
              </button>
            )}

            <div
              role="group"
              aria-label={copy.themeLabel}
              className="inline-flex items-center gap-1 p-1 bg-stone-200/75 dark:bg-[#091e27]/90 border border-stone-300/60 dark:border-teal-200/15 rounded-lg backdrop-blur-sm"
            >
              <button
                type="button"
                onClick={() => setTheme('light')}
                aria-pressed={theme === 'light'}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-semibold rounded-md transition-colors duration-150 whitespace-nowrap shrink-0 cursor-pointer ${
                  theme === 'light'
                    ? 'bg-white dark:bg-[#133645] text-slate-900 dark:text-[#f5efe2] shadow-xs'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Sun className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{copy.themeLightLabel}</span>
              </button>
              <button
                type="button"
                onClick={() => setTheme('dark')}
                aria-pressed={theme === 'dark'}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-semibold rounded-md transition-colors duration-150 whitespace-nowrap shrink-0 cursor-pointer ${
                  theme === 'dark'
                    ? 'bg-white dark:bg-[#133645] text-slate-900 dark:text-[#f5efe2] shadow-xs'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Moon className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{copy.themeDarkLabel}</span>
              </button>
            </div>
          </div>
        </div>

        {/* Session History Switcher (when 2+ documents analyzed in this session) */}
        {sessionHistory.length > 1 && (
          <div className="no-print flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-600 dark:text-slate-300 mr-1">
              <History className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{copy.sessionHistoryLabel}:</span>
            </span>
            {sessionHistory.map((entry) => (
              <button
                key={entry.id}
                type="button"
                onClick={() => handleSelectSessionEntry(entry)}
                className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition-colors truncate max-w-xs cursor-pointer ${
                  entry.id === activeSessionId
                    ? 'bg-[#0f3d4c] dark:bg-[#e5cd9b] text-white dark:text-[#071921] border-[#0f3d4c] dark:border-[#e5cd9b]'
                    : 'bg-white/85 dark:bg-[#0c222c]/85 text-slate-700 dark:text-slate-200 border-stone-200/90 dark:border-teal-200/15 hover:bg-white dark:hover:bg-[#133645]'
                }`}
              >
                {entry.label}
              </button>
            ))}
          </div>
        )}

        {/* Upload Portal */}
        <UploadPortal
          copy={copy}
          inputMode={inputMode}
          onInputModeChange={(mode) => {
            setInputMode(mode);
            setErrorMessage(null);
          }}
          selectedFile={selectedFile}
          onFileSelect={(file) => {
            setSelectedFile(file);
            setErrorMessage(null);
          }}
          documentUrl={documentUrl}
          onDocumentUrlChange={(url) => {
            setDocumentUrl(url);
            setErrorMessage(null);
          }}
          pastedText={pastedText}
          onPastedTextChange={(text) => {
            setPastedText(text);
            setErrorMessage(null);
          }}
          isAnalyzing={isAnalyzing}
          onAnalyze={() => handleAnalyze()}
          onLoadSample={handleLoadSample}
          hasActiveAnalysis={analysis !== null && analysis.documentKind !== 'unsupported'}
          isExpanded={isPortalExpanded}
          onToggleExpand={() => setIsPortalExpanded((prev) => !prev)}
          activeDocTitle={analysis?.documentTitle}
        />

        {/* Error State */}
        {errorMessage && (
          <div
            role="alert"
            className="bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-800/70 rounded-xl p-5 flex items-start gap-3"
          >
            <AlertCircle className="w-5 h-5 text-red-700 dark:text-red-400 shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-red-900 dark:text-red-200">{copy.errorTitle}</h2>
              <p className="mt-1 text-sm text-red-800 dark:text-red-300 leading-relaxed">{errorMessage}</p>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isAnalyzing && <AnalysisSkeleton />}

        {/* Scope Rejection State */}
        {!isAnalyzing && analysis && analysis.documentKind === 'unsupported' && (
          <section className="bg-white/90 dark:bg-[#0c222c]/88 backdrop-blur-sm border border-amber-300 dark:border-amber-700/70 rounded-xl p-6 sm:p-8">
            <div className="flex items-start gap-4 max-w-3xl">
              <div className="w-10 h-10 rounded-lg bg-amber-50 dark:bg-amber-950/50 border border-amber-200 dark:border-amber-800/70 flex items-center justify-center text-amber-800 dark:text-amber-300 shrink-0">
                <ShieldOff className="w-5 h-5" aria-hidden="true" />
              </div>
              <div>
                <h2 className="font-display text-lg font-bold text-slate-900 dark:text-slate-100">
                  {copy.outOfScopeTitle}
                </h2>
                <p className="mt-2 text-sm sm:text-base text-slate-700 dark:text-slate-300 leading-relaxed">
                  {analysis.scopeRejectionReason}
                </p>
                <div className="mt-5">
                  <button
                    type="button"
                    onClick={handleReset}
                    className="px-4 py-2 text-sm font-semibold text-white bg-[#0f3d4c] hover:bg-[#144f62] dark:bg-[#e5cd9b] dark:hover:bg-[#edd9ae] dark:text-[#071921] rounded-lg transition-colors cursor-pointer"
                  >
                    {copy.outOfScopeAction}
                  </button>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Populated Analysis (Rental, Employment or Insurance) & Follow-up Q&A */}
        {!isAnalyzing && analysis && analysis.documentKind !== 'unsupported' && (
          <>
            {analysis.documentKind === 'rental' || analysis.documentKind === 'employment' ? (
              <AnalysisView copy={copy} analysis={analysis} />
            ) : (
              <InsuranceView copy={copy} analysis={analysis} />
            )}
            <AgreementQa
              copy={copy}
              language={language}
              quickPrompts={
                analysis.documentKind === 'employment'
                  ? copy.askQuickPromptsEmployment
                  : analysis.documentKind === 'rental'
                  ? copy.askQuickPromptsRental
                  : copy.askQuickPromptsInsurance
              }
              messages={qaMessages}
              isAsking={isAsking}
              error={qaError}
              onAsk={handleAskQuestion}
            />
          </>
        )}
          </>
        )}
      </main>

      <footer className="border-t border-stone-200/85 dark:border-teal-200/15 bg-white/80 dark:bg-[#091e27]/82 backdrop-blur-md mt-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
          <p className="leading-relaxed max-w-4xl">{copy.disclaimer}</p>
          <span className="font-medium text-slate-700 dark:text-[#e5cd9b] whitespace-nowrap shrink-0">
            {copy.brand}
          </span>
        </div>
      </footer>
    </div>
  );
}
