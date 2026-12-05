import type { AtlasResult, ResearchResult } from './atlas';

export type Language = 'English' | 'Hindi' | 'Marathi';

export interface IndexedDocument {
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
      (typeof detail?.action === 'string' && typeof detail?.code === 'string' &&
        [detail.provider === 'cloudflare' ? 'Cloudflare Workers AI.' : '', detail.action,
          `Error ${detail.code}.`].filter(Boolean).join(' ')) ||
      (typeof detail === 'string' && detail) ||
        validation ||
        (response.status >= 500
          ? 'ClearClause is temporarily unavailable. Try again in a moment.'
          : 'The request could not be completed.')
    );
  }
  return data;
}

export async function uploadPdf(file: File): Promise<IndexedDocument> {
  const form = new FormData();
  form.append('file', file);
  const result = (await post('/upload', form)) as Partial<IndexedDocument> | null;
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

export async function requestAtlas(document: IndexedDocument, language: Language, nodeId?: string) {
  const { document_id, conversation_id } = document;
  const result = await post(nodeId ? '/atlas/expand' : '/atlas/generate',
    JSON.stringify({ document_id, conversation_id, language, node_id: nodeId }),
    { 'Content-Type': 'application/json' }) as AtlasResult | null;
  if (result?.graph?.document_id !== document_id || !Array.isArray(result.graph.nodes) ||
      !result.graph.nodes.some(node => node.id === result.graph.root_id)) {
    throw new Error('The API did not return a usable Atlas for this document.');
  }
  return result;
}

export async function requestAtlasResearch(document: IndexedDocument, language: Language,
  topic: string, jurisdiction: string) {
  const { document_id, conversation_id } = document;
  const result = await post('/atlas/research', JSON.stringify({
    document_id, conversation_id, language, topic, jurisdiction,
  }), { 'Content-Type': 'application/json' }) as ResearchResult | null;
  if (!Array.isArray(result?.ideas) || !Array.isArray(result?.sources) ||
      !Array.isArray(result?.findings) || !result.findings.length ||
      result.findings.some(finding => !finding || typeof finding.heading !== 'string' ||
        typeof finding.answer !== 'string' || typeof finding.source_url !== 'string')) {
    throw new Error('The API did not return a usable public answer. If you just updated ClearClause, restart FastAPI.');
  }
  return result;
}
