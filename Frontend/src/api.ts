export type Language = 'English' | 'Hindi' | 'Marathi';

export interface IndexedDocument {
  filename: string;
  document_id: string;
  conversation_id: string;
  chunk_count: number;
  status: 'indexed';
}

export interface Citation {
  source: string;
  page: number;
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

const MULTIPART_PDF_BYTES = 4 * 1024 * 1024;

async function post(path: string, body: BodyInit, headers?: HeadersInit): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(path, { method: 'POST', body, headers });
  } catch {
    throw new Error('Could not reach ClearClause. Check that the API is running and try again.');
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    if (response.status === 413 && !detail) {
      throw new Error('This PDF exceeds the upload limit for this deployment.');
    }
    const validation = Array.isArray(detail)
      ? detail.map((issue) => issue?.msg).filter(Boolean).join(' · ')
      : '';
    throw new Error(
      (typeof detail === 'string' && detail) ||
        validation ||
        (response.status >= 500
          ? 'ClearClause is temporarily unavailable. Try again in a moment.'
          : 'The request could not be completed.')
    );
  }
  return data;
}

function postJson(path: string, data: object) {
  return post(path, JSON.stringify(data), { 'Content-Type': 'application/json' });
}

function uploadMultipart(file: File) {
  const form = new FormData();
  form.append('file', file);
  return post('/api/upload', form);
}

async function uploadLargePdf(file: File) {
  const upload = await postJson('/api/upload/prepare', {
    filename: file.name,
    size: file.size,
  }) as { transport?: string; upload_id?: string; url?: string } | null;
  if (upload?.transport === 'multipart') return uploadMultipart(file);
  if (upload?.transport !== 'direct' || !upload.url || !upload.upload_id) {
    throw new Error('The API did not return a usable upload URL.');
  }

  const response = await fetch(upload.url, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/pdf', 'If-None-Match': '*' },
    body: file,
    redirect: 'error',
  }).catch(() => null);
  if (!response?.ok) throw new Error('Could not transfer the PDF. Try uploading it again.');

  return postJson('/api/upload/complete', { upload_id: upload.upload_id, filename: file.name });
}

export async function uploadPdf(file: File): Promise<IndexedDocument> {
  const upload = file.size > MULTIPART_PDF_BYTES ? uploadLargePdf(file) : uploadMultipart(file);
  const result = await upload as Partial<IndexedDocument> | null;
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
  const result = await postJson('/api/chat', {
    document_id, conversation_id, question, language,
  }) as ChatResponse | null;

  if (typeof result?.answer !== 'string' || !result.answer.trim()) {
    throw new Error('The API did not return an answer.');
  }
  return result;
}
