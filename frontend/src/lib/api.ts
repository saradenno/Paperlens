// Calls to the PaperLens backend (same origin). The access code is sent with each request.
import type { MissingStatus, Passage } from './answer';

export type Paper = { paper_id: string; title: string; article_only: boolean; n_paragraphs: number };
export type Info = { notice: string; k: number; model: string; app: string; pipeline: string; verified: boolean };
export type RunRecord = {
  run_id: string; saved_utc: string; app: string; pipeline: string; pipeline_verified: boolean;
  settings: Record<string, unknown>; paper_id: string; title: string; question: string; mode: 'rag' | 'baseline';
  retrieved: Passage[]; request_body: unknown; http_status: number; finish_reason: string | null;
  usage: Record<string, unknown> | null; model_returned: string | null; attempts: unknown[];
  answer_raw: string; answer_text: string; missing_status: MissingStatus; missing_text: string | null;
  citations: { cited: number[]; supplied: number[]; not_supplied: number[] };
};
export type FeedbackRecord = { run_id: string; rating: 'helpful' | 'problem'; category: string | null; comment: string | null; saved_utc: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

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
  ask: (code: string, paper_id: string, question: string, mode: 'rag' | 'baseline') =>
    call<RunRecord>('/api/ask', code, { paper_id, question, mode }),
  feedback: (code: string, run_id: string, rating: 'helpful' | 'problem', category: string | null, comment: string | null) =>
    call<FeedbackRecord>('/api/feedback', code, { run_id, rating, category, comment }),
};
