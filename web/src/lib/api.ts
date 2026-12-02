import "server-only";

import type { ApiResult, ChunkDetail, CorpusSummary, Metrics, QueryResponse } from "@/lib/types";

// The FilingQA API (PRD 9). Server-side only: a live answer takes longer than the
// dev proxy's 30 s timeout, so the browser never calls /query directly.
export const API_BASE = process.env.API_BASE ?? "http://localhost:8000";

const QUERY_TIMEOUT_MS = 110_000; // leave time to render the error before the page's 120 s limit

const publicError = (status: number) => ({
  ok: false as const,
  status,
  detail: status === 404 ? "The requested record was not found." : "The filings service could not complete the request.",
});

async function call<T>(
  path: string, init?: RequestInit, validate?: (body: unknown) => body is T,
): Promise<ApiResult<T>> {
  try {
    const res = await fetch(`${API_BASE}${path}`, { ...init, cache: "no-store" });
    if (!res.ok) return publicError(res.status);
    const body: unknown = await res.json().catch((error) => {
      if (init?.signal?.aborted) throw error;
      return null;
    });
    if (body === null || (validate && !validate(body))) {
      return { ok: false, status: 502, detail: "The filings service returned an invalid response." };
    }
    return { ok: true, status: res.status, body: body as T };
  } catch {
    if (init?.signal?.aborted) {
      return { ok: false, status: 504, detail: "The answer took too long. Please try again." };
    }
    return publicError(503);
  }
}

const object = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown) => typeof v === "string";
const number = (v: unknown) => typeof v === "number" && Number.isFinite(v);
const nullableText = (v: unknown) => v == null || text(v);
const evidence = (v: unknown) => object(v) && text(v.chunk_id) && text(v.excerpt);

function isQueryResponse(body: unknown): body is QueryResponse {
  if (!object(body) || !object(body.metadata)) return false;
  const { verdict, metadata, claims, citations, nearest_evidence } = body;
  return (
    (verdict === "PASS" || verdict === "PARTIAL" || verdict === "PENDING_NLI" || verdict === "ABSTAIN") &&
    number(metadata.latency_ms) && (metadata.cost_usd === null || number(metadata.cost_usd)) &&
    number(metadata.chunks_used) && number(metadata.chunks_retrieved) && nullableText(metadata.intent) &&
    (body.confidence === null || number(body.confidence)) &&
    nullableText(body.abstain_reason) && nullableText(body.model_served) &&
    Array.isArray(claims) && claims.every((c) =>
      object(c) && text(c.claim_id) && text(c.text) && Array.isArray(c.citations) && c.citations.every(text) &&
      nullableText(c.restated_in) && nullableText(c.xbrl_fact_value)) &&
    Array.isArray(citations) && citations.every((c) =>
      object(c) && evidence(c) && text(c.company_name) && text(c.ticker) && text(c.form_type) &&
      number(c.fiscal_year) && (c.fiscal_quarter === null || number(c.fiscal_quarter)) && nullableText(c.item_code) &&
      text(c.chunk_type)) &&
    (nearest_evidence === undefined || (Array.isArray(nearest_evidence) && nearest_evidence.every(evidence)))
  );
}

export function query(question: string) {
  const configured = Number(process.env.FILINGQA_QUERY_TIMEOUT_MS);
  const timeout = Number.isInteger(configured) && configured > 0
    ? Math.min(configured, QUERY_TIMEOUT_MS) : QUERY_TIMEOUT_MS;
  return call<QueryResponse>("/api/v1/query", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ question }),
    signal: AbortSignal.timeout(timeout),
  }, isQueryResponse);
}

export function chunk(id: string) {
  return call<ChunkDetail>(`/api/v1/chunks/${encodeURIComponent(id)}`);
}

export function corpusSummary() {
  return call<CorpusSummary>("/api/v1/corpus/summary");
}

export function metrics() {
  return call<Metrics>("/api/v1/metrics");
}
