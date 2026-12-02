export type Mode = "coverage" | "hybrid" | "bm25" | "naive";
export type Doc = { id: string; name: string; sha256: string; tokens: number; size: number; created: string; chunk_count: number; duplicate?: boolean };
export type Source = {
  chunk_id: string; document_id: string; document_name: string; heading: string; token_count: number; score: number; reason?: string;
  preview?: string; explanation: string; citation?: string; source_location: { line_start: number; line_end: number; page?: number };
};
export type Metrics = {
  original_tokens: number; selected_tokens: number; compiled_tokens: number; manifest_tokens: number; omitted_tokens: number;
  token_reduction: number; budget_utilization: number; retrieval_ms: number; latency_ms: number;
  original_cost: number; compiled_cost: number; cost_savings: number; tokenizer: string;
  selected_chunks: number; omitted_chunks: number; price_per_million: number;
};
export type Compilation = {
  id: string; created: string; query: string; document_ids: string[]; token_budget: number; retrieval_mode: Mode;
  retrieval_backend: string; markdown: string; selected: Source[]; manifest: Source[]; metrics: Metrics;
  facets: {text: string; covered: boolean}[];
};
export type History = Pick<Compilation, "id" | "created" | "query" | "document_ids" | "token_budget" | "retrieval_mode" | "metrics">;
export type Task = { document_ids: string[]; query: string; token_budget: number; retrieval_mode: Mode; semantic: boolean; input_price?: number };
export type Prefs = { budget: number; mode: Mode; size: number; overlap: number; semantic: boolean; price?: number };
export const defaultPrefs: Prefs = { budget: 1200, mode: "coverage", size: 360, overlap: 24, semantic: true };
export function prefs(): Prefs {
  try { return { ...defaultPrefs, ...JSON.parse(localStorage.getItem("cc-prefs") ?? "{}") }; }
  catch { return defaultPrefs; }
}
export function modelTask(): Pick<Task, "document_ids" | "query" | "token_budget" | "retrieval_mode"> | null {
  try { return JSON.parse(sessionStorage.getItem("cc-model-task") ?? "null"); }
  catch { return null; }
}

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { cache: "no-store", ...init });
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) throw new ApiError(
    body?.error?.message ?? "The API is unavailable. Check that the backend is running.", response.status,
  );
  return body as T;
}

export function post<T>(path: string, body?: object): Promise<T> {
  return api<T>(path, { method: "POST", headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined });
}
export const number = new Intl.NumberFormat("en-US");
export const usd = (value: number) => `$${value.toFixed(6)}`;
export const message = (error: unknown) => error instanceof Error ? error.message : String(error);
export function download(name: string, data: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
