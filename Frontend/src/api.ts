export type Language = 'English' | 'Hindi' | 'Marathi';

export interface IndexedDocument {
  timeline?: { pages: number; skipped_pages?: Record<string, string>; events: { text: string; date: string | null; page: number; excerpt: string }[] };
  filename: string;
  document_id: string;
  conversation_id: string;
  chunk_count: number;
  status: 'indexed';
  title?: string;
  source_url?: string;
}

export interface Citation {
  source: string;
  page?: number;
  source_type?: string;
  source_url?: string;
  title?: string;
  heading?: string;
  excerpt?: string;
  document_id?: string;
}

export interface ChatResponse {
  answer: string;
  citations: Record<string, Citation>;
  status: string;
  validation?: { invalid?: string[] };
  message_id?: string;
  history_saved?: boolean;
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '');

async function post(path: string, body: BodyInit, headers?: HeadersInit): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(baseUrl + path, { method: 'POST', body, headers });
  } catch {
    throw new Error('Could not reach ClearClause. Check that the API is running and try again.');
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const validation = Array.isArray(detail)
      ? detail.map((issue) => issue?.msg).filter(Boolean).join(' · ')
      : '';
    throw new Error(
      (typeof detail?.message === 'string' && detail.message) ||
        (typeof detail === 'string' && detail) ||
        validation ||
        (response.status >= 500
          ? 'ClearClause is temporarily unavailable. Try again in a moment.'
          : 'The request could not be completed.')
    );
  }
  return data;
}

export async function uploadPdf(file: File, onStage?: (stage: string) => void): Promise<IndexedDocument> {
  const form = new FormData();
  form.append('file', file);
  const token = crypto.randomUUID?.();
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  async function poll() {
    try {
      const response = await fetch(baseUrl + '/upload/progress/' + token, { signal: controller.signal, cache: 'no-store' });
      const { stage } = await response.json();
      if (!controller.signal.aborted && stage === 'reading') onStage?.('Reading pages…');
      if (!controller.signal.aborted && stage === 'building') onStage?.('Building search index…');
    } catch { /* The upload response remains authoritative. */ }
    if (!controller.signal.aborted) timer = setTimeout(poll, 300);
  }
  if (token) timer = setTimeout(poll, 100);
  let result: Partial<IndexedDocument> | null;
  try {
    result = await post(token ? '/upload?progress=' + token : '/upload', form) as Partial<IndexedDocument> | null;
  } finally {
    controller.abort();
    clearTimeout(timer);
  }
  if (
    result?.status !== 'indexed' ||
    !result.document_id ||
    !result.conversation_id ||
    typeof result.filename !== 'string' ||
    typeof result.chunk_count !== 'number'
  ) {
    throw new Error('The API did not return a usable document session.');
  }
  return result as IndexedDocument;
}

export async function askQuestion(
  document: IndexedDocument,
  question: string,
  language: Language,
): Promise<ChatResponse> {
  const { document_id, conversation_id } = document;
  const result = (await post(
    '/chat',
    JSON.stringify({ document_id, conversation_id, question, language }),
    { 'Content-Type': 'application/json' },
  )) as ChatResponse | null;

  if (typeof result?.answer !== 'string' || !result.answer.trim()) {
    throw new Error('The API did not return an answer.');
  }
  return result;
}

export async function uploadUrl(url: string): Promise<IndexedDocument> {
  const result = await post('/upload-url', JSON.stringify({ url }), { 'Content-Type': 'application/json' }) as IndexedDocument;
  if (result?.status !== 'indexed' || !result.document_id || !result.conversation_id ||
      typeof result.title !== 'string' || typeof result.source_url !== 'string' || typeof result.chunk_count !== 'number') {
    throw new Error('The API did not return a usable webpage session.');
  }
  return { ...result, filename: result.title };
}
