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

export type UserReport = {
  id: number;
  match_result_id: number;
  interview_session_id: number | null;
  rule_version: string;
  created_at: string;
  snapshot: {
    sources: {
      resume: { version: number | null; content_hash: string | null };
      job: { version: number | null; title: string };
      github_repositories: Array<{ repository: string; visibility: string; branch: string | null; commit: string }>;
    };
    analysis: {
      scores: { total: string; python_core: string; required_technology: string; practical_experience: string };
      conclusion: string;
      summary: string;
      suggestions: string[];
      critical_requirements: Array<{ requirement: string; status: number; job_excerpt: string }>;
      evidence: Array<{ capability: string; status: number; source_kind: string; source_reference: string; summary: string }>;
    };
    interview: null | { coverage: number; coverage_target: number | null; answer_depth: number };
    limitations: string[];
  };
};

export type ReportComparison = {
  current: { id: number; created_at: string; summary: { total_score: string; conclusion: string } };
  previous: { id: number; created_at: string; summary: { total_score: string; conclusion: string } } | null;
  source_pair: { resume_version_id: number | null; job_version_id: number | null };
  changes: {
    scores: Record<string, { previous: string | null; current: string | null; delta: number | null }>;
    critical_requirements: Array<{ name: string; previous: number | null; current: number | null }>;
    evidence: Array<{ name: string; previous: number | null; current: number | null }>;
    interview: Record<string, { previous: number | null; current: number | null; delta: number | null }>;
  };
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
export function createReport(matchResultId: number, interviewSessionId?: number) {
  return request<UserReport>("/api/v1/reports", {
    method: "POST",
    body: JSON.stringify({
      match_result_id: matchResultId,
      ...(interviewSessionId === undefined ? {} : { interview_session_id: interviewSessionId }),
    }),
  });
}
export function getReport(reportId: number) { return request<UserReport>(`/api/v1/reports/${reportId}`); }
export function getReportComparison(reportId: number) { return request<ReportComparison>(`/api/v1/reports/${reportId}/comparison`); }

export async function downloadReportPdf(reportId: number): Promise<void> {
  const response = await fetch(`/api/v1/reports/${reportId}/pdf`, { credentials: "include" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as ErrorBody;
    const detail = typeof body.detail === "object" ? body.detail?.message : body.detail;
    throw new Error(detail ?? "無法匯出 PDF 報告");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `履歷分析報告-${reportId}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export async function downloadReportComparisonPdf(reportId: number): Promise<void> {
  const response = await fetch(`/api/v1/reports/${reportId}/comparison/pdf`, { credentials: "include" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as ErrorBody;
    const detail = typeof body.detail === "object" ? body.detail?.message : body.detail;
    throw new Error(detail ?? "Unable to download the comparison PDF.");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `report-comparison-${reportId}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
