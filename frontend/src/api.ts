import type {
  ApproveResponse,
  CompareResponse,
  DemoResetResponse,
  DisputeDetail,
  DisputeSummary,
  EvaluationApiResponse,
  HealthStatus,
  PipelineOutput,
  TimelineResponse,
} from "./types";

const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  accessCode?: string,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (accessCode && accessCode.trim()) {
    headers.set("X-Access-Code", accessCode.trim());
  }

  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      }
    } catch {
      // Ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

export function formatInr(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount);
}

export function formatCategory(cat: string): string {
  return cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export const api = {
  getHealth: () => requestJson<HealthStatus>("/health"),

  listDisputes: (datasetSplit = "demo_inbox") =>
    requestJson<DisputeSummary[]>(
      `/api/disputes?dataset_split=${encodeURIComponent(datasetSplit)}`,
    ),

  getDisputeDetail: (id: string) =>
    requestJson<DisputeDetail>(`/api/disputes/${encodeURIComponent(id)}`),

  recommend: (id: string, memoryEnabled: boolean, accessCode: string) =>
    requestJson<PipelineOutput>(
      `/api/disputes/${encodeURIComponent(id)}/recommend`,
      {
        method: "POST",
        body: JSON.stringify({ memory_enabled: memoryEnabled, scope_id: "demo" }),
      },
      accessCode,
    ),

  compare: (id: string, accessCode: string) =>
    requestJson<CompareResponse>(
      `/api/disputes/${encodeURIComponent(id)}/compare?scope_id=demo`,
      { method: "POST" },
      accessCode,
    ),

  approve: (
    id: string,
    payload: {
      approved_action: "fight" | "accept";
      evidence_submitted: string[];
      edited_draft: string;
      seller_note: string;
    },
    accessCode: string,
  ) =>
    requestJson<ApproveResponse>(
      `/api/disputes/${encodeURIComponent(id)}/approve`,
      {
        method: "POST",
        body: JSON.stringify({ ...payload, scope_id: "demo" }),
      },
      accessCode,
    ),

  getTimeline: () => requestJson<TimelineResponse>("/api/timeline"),

  getEvaluation: () => requestJson<EvaluationApiResponse>("/api/evaluation"),

  resetDemo: (accessCode: string, syncHindsight = true) =>
    requestJson<DemoResetResponse>(
      "/api/demo/reset",
      {
        method: "POST",
        body: JSON.stringify({ seed: 42, sync_hindsight: syncHindsight, scope_id: "demo" }),
      },
      accessCode,
    ),
};
