import { useEffect, useId, useRef, useState } from 'react';
import { FileCheck2, FileText, LoaderCircle, Upload } from 'lucide-react';
import type { IndexedDocument } from '../api';

const MAX_PDF_BYTES = 20 * 1024 * 1024;

interface UploadPortalProps {
  stage: string;
  document: IndexedDocument | null;
  isUploading: boolean;
  isAsking: boolean;
  error: string | null;
  onUpload: (file: File) => void;
  onDraft: (dirty: boolean) => void;
}

export function UploadPortal({ stage, document, isUploading, isAsking, error, onUpload, onDraft }: UploadPortalProps) {
  const input = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [selected, setSelected] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!selected) { setPreview(''); return; }
    const url = URL.createObjectURL(new Blob([selected], { type: 'application/pdf' }));
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [selected]);
  const busy = isUploading || isAsking;

  function select(files: FileList | null) {
    if (busy || !files?.length) return;
    onDraft(true);
    setSelected(null);
    setFileError(null);

    const file = files[0];
    if (files.length !== 1 || !/\.pdf$/i.test(file.name)) {
      setFileError('Choose one PDF file.');
    } else if (file.size === 0) {
      setFileError('This PDF is empty. Choose another file.');
    } else if (file.size > MAX_PDF_BYTES) {
      setFileError('This PDF exceeds the 20 MB limit.');
    } else {
      setSelected(file);
    }
  }

  return (
    <section id="upload" className="panel intake-panel" aria-labelledby="upload-heading">
      <div className="mb-5">
        <h2 id="upload-heading">Upload your agreement</h2>
        <p className="mt-1 text-sm text-muted" id={hintId}>One PDF, up to 20 MB.</p>
      </div>
      <form onSubmit={(event) => {
        event.preventDefault();
        if (selected && !busy) onUpload(selected);
      }}>
        <input
          type="file"
          accept=".pdf,application/pdf"
          ref={input}
          hidden
          onChange={(event) => {
            select(event.currentTarget.files);
            event.currentTarget.value = '';
          }}
        />
        <button
          type="button"
          className={'drop-zone ' + (dragging ? 'drop-zone-active' : '')}
          aria-describedby={hintId}
          disabled={busy}
          onClick={() => input.current?.click()}
          onDragOver={(event) => {
            event.preventDefault();
            if (!busy) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            select(event.dataTransfer.files);
          }}
        >
          {selected ? <FileText aria-hidden="true" size={24} /> : <Upload aria-hidden="true" size={24} />}
          <span className="break-all font-semibold">{selected?.name ?? 'Choose a PDF or drop it here'}</span>
        </button>
        {preview && <div className="mt-3">
          <iframe title="Selected PDF preview" src={preview} className="w-full rounded-lg" />
          <a href={preview} target="_blank" rel="noreferrer" className="underline">Open local PDF preview</a>
        </div>}
        {(fileError || error) && <p className="feedback-error mt-3" role="alert">{fileError || error}</p>}
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button className="primary-button" type="submit" disabled={!selected || busy}>
            {isUploading && <LoaderCircle size={17} className="animate-spin" aria-hidden="true" />}
            {isUploading ? 'Uploading PDF…' : document ? 'Replace document' : 'Upload PDF'}
          </button>
          <div role="status" className="min-w-0 text-sm text-muted">
            {isUploading ? stage : !error && document && (
              <span className="flex items-start gap-2">
                <FileCheck2 className="shrink-0" size={17} aria-hidden="true" />
                <span className="break-all"><strong>{document.filename}</strong> is ready for questions.</span>
              </span>
            )}
          </div>
        </div>
      </form>
    </section>
  );
}
