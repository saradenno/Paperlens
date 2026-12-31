// Calls to the PaperLens backend (same origin). The access code is sent with each request.
import type { MissingStatus, Passage } from './answer';

export type Paper = { paper_id: string; title: string; article_only: boolean; n_paragraphs: number; uploaded?: boolean; pages?: number };
export type Info = { notice: string; upload_notice?: string; upload_limits?: { max_mb: number; max_pages: number }; k: number; model: string; app: string; pipeline: string; verified: boolean };
export type UploadResult = { title: string; extraction_version: string; pages: number; first_page?: number; passages: { pid: number; page: number | null; pages: number[]; text: string }[] };
export type RunRecord = {
  run_id: string; saved_utc: string; app: string; pipeline: string; pipeline_verified: boolean;
  settings: Record<string, unknown>; paper_id: string; title: string; question: string; mode: 'rag' | 'baseline';
  retrieved: Passage[]; request_body: unknown; http_status: number; finish_reason: string | null;
  usage: Record<string, unknown> | null; model_returned: string | null; attempts: unknown[];
  answer_raw: string; answer_text: string; missing_status: MissingStatus; missing_text: string | null;
  citations: { cited: number[]; supplied: number[]; not_supplied: number[] };
  /** 'upload': an uploaded paper, labelled as not evaluated (app v1.4). Absent in older records = PeerQA. */
  source?: 'peerqa' | 'upload'; evaluated?: boolean;
};
export type FeedbackRecord = { run_id: string; rating: 'helpful' | 'problem'; category: string | null; comment: string | null; saved_utc: string };

export type JobStatus = {
  job_id: string; state: 'queued' | 'running' | 'waiting_rate_limit' | 'done' | 'error'; mode: 'rag' | 'baseline';
  position?: number; wait_s?: number; retry_number?: number; max_retries?: number; limit?: string;
  result?: RunRecord; error?: { status: number; message: string; limit?: string };
};

export class ApiError extends Error {
  /** kind (app v1.8, uploads): "type", "broken", "scan", "too_long", "too_large", "lost" (no connection) or "other". */
  constructor(public status: number, message: string, public kind = 'other') { super(message); }
}

export type UploadHandle = { promise: Promise<UploadResult>; abort: () => void };

async function call<T>(path: string, code: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Access-Code': code },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'The server could not be reached. If it was asleep, it can take about a minute to wake up; please try again.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, (data as { error?: string; detail?: string }).error ?? `The server answered with status ${res.status}.`);
  return data as T;
}

export const api = {
  health: () => call<{ status: string; verified: boolean }>('/api/health', ''),
  info: () => call<Info>('/api/info', ''),
  papers: (code: string) => call<Paper[]>('/api/papers', code),
  /** Queues the question on the server, then polls until it is answered. Questions from all
   *  testers are answered one at a time; onStatus reports the place in line and any wait. */
  ask: async (code: string, paper_id: string, question: string, mode: 'rag' | 'baseline',
    onStatus?: (s: JobStatus) => void, upload?: unknown): Promise<RunRecord> => {
    let status = await call<JobStatus>('/api/ask', code, { paper_id, question, mode, ...(upload ? { upload } : {}) });
    let networkErrors = 0;
    const started = Date.now();
    while (status.state !== 'done' && status.state !== 'error') {
      onStatus?.(status);
      if (Date.now() - started > 10 * 60 * 1000) throw new ApiError(0, 'Your question took too long to answer. Please try again.');
      await new Promise((r) => setTimeout(r, 1000));
      try { status = await call<JobStatus>(`/api/ask/${status.job_id}`, code); networkErrors = 0; }
      catch (err) {
        if (err instanceof ApiError && err.status === 0 && ++networkErrors < 5) continue;
        throw err;
      }
    }
    if (status.state === 'error') throw new ApiError(status.error?.status ?? 500, status.error?.message ?? 'Your question could not be answered.');
    return status.result as RunRecord;
  },
  /** Sends one PDF to be extracted in memory; nothing is stored on the server. onSent is called
   *  once the whole file has reached the server (app v1.8: the loading screen follows this real
   *  step). firstPage reads a 40-page window of a longer PDF. The upload can be cancelled. */
  upload: (code: string, file: Blob, opts: { firstPage?: number; onSent?: () => void } = {}): UploadHandle => {
    const xhr = new XMLHttpRequest();
    const promise = new Promise<UploadResult>((resolve, reject) => {
      xhr.open('POST', `/api/upload${opts.firstPage ? `?first_page=${opts.firstPage}` : ''}`);
      xhr.setRequestHeader('Content-Type', 'application/pdf');
      xhr.setRequestHeader('X-Access-Code', code);
      xhr.upload.onload = () => opts.onSent?.();
      xhr.onerror = () => reject(new ApiError(0, 'The connection dropped while sending your PDF.', 'lost'));
      xhr.ontimeout = xhr.onerror;
      xhr.onabort = () => reject(new ApiError(-1, 'The upload was cancelled.', 'cancelled'));
      xhr.onload = () => {
        let data: { error?: string; kind?: string } = {};
        try { data = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data as unknown as UploadResult);
        else reject(new ApiError(xhr.status, data.error ?? `The server answered with status ${xhr.status}.`, data.kind ?? (xhr.status === 413 ? 'too_large' : 'other')));
      };
      xhr.send(file);
    });
    return { promise, abort: () => xhr.abort() };
  },
  feedback: (code: string, run_id: string, rating: 'helpful' | 'problem', category: string | null, comment: string | null) =>
    call<FeedbackRecord>('/api/feedback', code, { run_id, rating, category, comment }),
};
