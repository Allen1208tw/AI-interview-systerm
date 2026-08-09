import type { RepositorySelection } from "../github/RepositoryManagementPanel";

type ErrorBody = { detail?: string | { message?: string } };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  const body = (await response.json().catch(() => ({}))) as T & ErrorBody;
  if (!response.ok) {
    const detail = typeof body.detail === "object" ? body.detail?.message : body.detail;
    throw new Error(detail ?? "匹配分析操作失敗，請稍後再試。");
  }
  return body;
}

export type Preflight = {
  support_status: "supported" | "unsupported" | "insufficient_information";
  reason: string | null;
  requirements: Array<{ name?: string; requirement?: string }>;
  critical_thresholds: Array<{ name?: string; requirement?: string }>;
};

export type AnalysisEstimate = { min_seconds: number; max_seconds: number };

export type AnalysisJob = {
  id: number;
  status: "queued" | "running" | "paused" | "completed" | "cancelled";
  stage: "repository_reading" | "evidence_extraction" | "job_analysis" | "result_generation" | "cancelled";
  estimated_min_seconds: number;
  estimated_max_seconds: number;
  partial_analysis: boolean;
  excluded_repositories: string[];
  failed_repository: string | null;
  failure_message: string | null;
};

export type MatchResultSummary = {
  id: number;
  scope_id: number;
  version: number;
  total_score: string;
  python_core_score: string;
  required_technology_score: string;
  practical_experience_score: string;
  conclusion: string;
  summary: string;
  github_disconnected: boolean;
  partial_analysis: boolean;
  excluded_repositories: string[];
  created_at: string;
};

export type MatchResult = MatchResultSummary & {
  suggestions: string[];
  evidence: Array<{ capability: string; status: number; source_kind: string; source_reference: string; summary: string }>;
  critical_requirements: Array<{ requirement: string; status: number; job_excerpt: string; analysis_snapshot: Record<string, unknown> }>;
};

export async function createMatchScope(resumeVersionId: number, jobVersionId: number, repositories: RepositorySelection[]) {
  return request<{ id: number }>("/api/v1/matches/scopes", {
    method: "POST",
    body: JSON.stringify({
      resume_version_id: resumeVersionId,
      job_version_id: jobVersionId,
      repositories: repositories.map((item) => ({
        repository: item.repository,
        visibility: item.visibility,
        branch: item.branch || null,
        commit: item.commit,
        paths: item.paths,
      })),
    }),
  });
}

export function preflightJob(scopeId: number, selectedJobId: number) {
  return request<Preflight>(`/api/v1/matches/scopes/${scopeId}/preflight`, {
    method: "POST", body: JSON.stringify({ selected_job_id: selectedJobId }),
  });
}

export function estimateAnalysis(scopeId: number) {
  return request<AnalysisEstimate>(`/api/v1/matches/scopes/${scopeId}/analysis-estimate`);
}

export function queueAnalysis(scopeId: number, estimate: AnalysisEstimate) {
  return request<AnalysisJob>(`/api/v1/matches/scopes/${scopeId}/analysis-jobs`, {
    method: "POST",
    body: JSON.stringify({ estimated_min_seconds: estimate.min_seconds, estimated_max_seconds: estimate.max_seconds }),
  });
}

export function getAnalysisJob(jobId: number) { return request<AnalysisJob>(`/api/v1/matches/analysis-jobs/${jobId}`); }
export function cancelAnalysis(jobId: number) { return request<AnalysisJob>(`/api/v1/matches/analysis-jobs/${jobId}/cancel`, { method: "POST" }); }
export function retryRepository(jobId: number) { return request<AnalysisJob>(`/api/v1/matches/analysis-jobs/${jobId}/retry-repository`, { method: "POST" }); }
export function ignoreRepository(jobId: number) { return request<AnalysisJob>(`/api/v1/matches/analysis-jobs/${jobId}/ignore-repository`, { method: "POST" }); }
export function listMatchResults() { return request<MatchResultSummary[]>("/api/v1/matches/results"); }
export function getMatchResult(resultId: number) { return request<MatchResult>(`/api/v1/matches/results/${resultId}`); }
