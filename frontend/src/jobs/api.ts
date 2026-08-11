import type { RepositorySelection } from "../github/RepositoryManagementPanel";

export type JobListing = {
  id?: number;
  source: string;
  external_id: string;
  title: string;
  company: string;
  location: string;
  experience: string;
  salary: string;
  summary: string;
  url: string;
  applicant_count?: string;
  applicant_count_kind?: "search_range" | "detail_exact" | "unavailable";
  information_sufficiency?: JobInformationSufficiency;
};

export type InformationIssue = {
  code: string;
  severity: "blocking" | "unknown";
  status?: "blocking" | "unknown" | "needs_strengthening";
  message: string;
  impact: string;
  source: string;
  remedy: string;
  evidence?: string[];
};

export type SourceHealth = {
  source: string;
  status: "ok" | "blocked" | "partially_blocked" | "unavailable";
  message: string;
  remedy: string;
};

export type JobInformationSufficiency = {
  level: "sufficient" | "partial" | "insufficient";
  can_analyze: boolean;
  message: string;
  issues: InformationIssue[];
};

export class InformationIssuesError extends Error {
  informationIssues: InformationIssue[];

  constructor(message: string, informationIssues: InformationIssue[]) {
    super(message);
    this.name = "InformationIssuesError";
    this.informationIssues = informationIssues;
  }
}

export type JobAnalysis = {
  id?: number;
  selected_job_id?: number;
  resume_version_id?: number;
  job_title: string;
  job_language_requirement: string;
  score: number;
  matched_terms: string[];
  missing_terms: string[];
  resume_skills: string[];
  required_skills: string[];
  explanation: string;
  improvement_suggestions: string[];
  education_assessment: string;
  language_assessment: string;
  education_evidence: string[];
  language_evidence: string[];
  job_requirement_evidence: string[];
  information_issues: InformationIssue[];
  repository_evidence: Array<{
    repository: string;
    visibility: "public" | "private";
    branch: string;
    commit: string;
    paths: string[];
  }>;
  repository_warnings?: string[];
};

export type AnalysisReportOptions = {
  resumes: Array<{ id: number; version: number }>;
  analyses: Array<{ id: number; version: number; resume_version_id: number; score: number; created_at: string }>;
  interviews: Array<{ id: number; version: number; resume_version_id: number; status: string; created_at: string }>;
};

export async function getAnalysisReportOptions(selectedJobId: number): Promise<AnalysisReportOptions> {
  const response = await fetch(`/api/v1/jobs/analysis-reports/options?selected_job_id=${selectedJobId}`, { credentials: "include" });
  const body = (await response.json()) as Partial<AnalysisReportOptions> & { detail?: string };
  if (!response.ok) throw new Error(body.detail ?? "無法取得報告版本");
  return { resumes: body.resumes ?? [], analyses: body.analyses ?? [], interviews: body.interviews ?? [] };
}

export async function downloadAnalysisReportPdf(analysisId: number, interviewId?: number): Promise<void> {
  const response = await fetch("/api/v1/jobs/analysis-reports/pdf", {
    method: "POST", headers: { "Content-Type": "application/json" }, credentials: "include",
    body: JSON.stringify({ analysis_id: analysisId, interview_id: interviewId }),
  });
  if (!response.ok) {
    const body = (await response.json()) as { detail?: string };
    throw new Error(body.detail ?? "無法下載分析報告 PDF");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a"); link.href = url; link.download = "履歷職缺分析報告.pdf"; link.click(); URL.revokeObjectURL(url);
}

export async function searchJobs(keyword: string, locations: string[]): Promise<{
  results: JobListing[];
  source_status: Record<string, string>;
  source_health?: SourceHealth[];
  information_issues?: InformationIssue[];
}> {
  const response = await fetch("/api/v1/jobs/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ keyword, locations }),
  });
  const body = (await response.json()) as {
    detail?: string;
    results?: JobListing[];
    source_status?: Record<string, string>;
    source_health?: SourceHealth[];
    information_issues?: InformationIssue[];
  };
  if (!response.ok) throw new Error(body.detail ?? "職缺搜尋失敗");
  return {
    results: body.results ?? [],
    source_status: body.source_status ?? {},
    source_health: body.source_health ?? [],
    information_issues: body.information_issues ?? [],
  };
}

export async function loadJobDetails(jobs: JobListing[]): Promise<JobListing[]> {
  const response = await fetch("/api/v1/jobs/details", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ jobs }),
  });
  const body = (await response.json()) as { detail?: string; results?: JobListing[] };
  if (!response.ok) throw new Error(body.detail ?? "職缺詳情讀取失敗");
  return body.results ?? [];
}

export async function importJob(job: Pick<JobListing, "title" | "url"> & { content: string }): Promise<JobListing> {
  const response = await fetch("/api/v1/jobs/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(job),
  });
  const body = (await response.json()) as JobListing & { detail?: string };
  if (!response.ok) throw new Error(body.detail ?? "職缺匯入失敗");
  return body;
}

export async function selectJob(job: JobListing): Promise<JobListing> {
  const response = await fetch("/api/v1/jobs/select", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(job),
  });
  const body = (await response.json()) as JobListing & { detail?: string };
  if (!response.ok) throw new Error(body.detail ?? "職缺選定失敗");
  return body;
}

export async function analyseJob(
  selectedJobId: number,
  resumeVersionId: number,
  repositories: RepositorySelection[] = [],
): Promise<JobAnalysis> {
  const response = await fetch("/api/v1/jobs/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({
      selected_job_id: selectedJobId,
      resume_version_id: resumeVersionId,
      repositories: repositories.map((item) => ({
        connection_id: item.repositoryId,
        ref: item.commit ?? item.branch,
        paths: item.paths,
      })),
    }),
  });
  const body = (await response.json()) as Partial<JobAnalysis> & {
    detail?: string | { information_issues?: InformationIssue[] };
  };
  if (!response.ok) {
    const issues = typeof body.detail === "object" ? body.detail.information_issues ?? [] : [];
    const message = typeof body.detail === "string" ? body.detail : issues[0]?.message ?? "履歷分析失敗";
    if (issues.length > 0) throw new InformationIssuesError(message, issues);
    throw new Error(message);
  }
  return {
    id: body.id,
    selected_job_id: body.selected_job_id,
    resume_version_id: body.resume_version_id,
    job_title: body.job_title ?? "",
    job_language_requirement: body.job_language_requirement ?? "",
    score: body.score ?? 0,
    matched_terms: body.matched_terms ?? [],
    missing_terms: body.missing_terms ?? [],
    resume_skills: body.resume_skills ?? [],
    required_skills: body.required_skills ?? [],
    explanation: body.explanation ?? "",
    improvement_suggestions: body.improvement_suggestions ?? [],
    education_assessment: body.education_assessment ?? "",
    language_assessment: body.language_assessment ?? "",
    education_evidence: body.education_evidence ?? [],
    language_evidence: body.language_evidence ?? [],
    job_requirement_evidence: body.job_requirement_evidence ?? [],
    information_issues: body.information_issues ?? [],
    repository_evidence: body.repository_evidence ?? [],
    repository_warnings: body.repository_warnings ?? [],
  };
}
