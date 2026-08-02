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
};

export async function searchJobs(keyword: string, locations: string[]): Promise<{ results: JobListing[]; source_status: Record<string, string> }> {
  const response = await fetch("/api/v1/jobs/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ keyword, locations }),
  });
  const body = (await response.json()) as { detail?: string; results?: JobListing[]; source_status?: Record<string, string> };
  if (!response.ok) throw new Error(body.detail ?? "職缺搜尋失敗");
  return { results: body.results ?? [], source_status: body.source_status ?? {} };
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

export async function analyseJob(selectedJobId: number, resumeVersionId: number): Promise<{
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
}> {
  const response = await fetch("/api/v1/jobs/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ selected_job_id: selectedJobId, resume_version_id: resumeVersionId }),
  });
  const body = (await response.json()) as {
    detail?: string;
    job_title?: string;
    job_language_requirement?: string;
    score?: number;
    matched_terms?: string[];
    missing_terms?: string[];
    resume_skills?: string[];
    required_skills?: string[];
    explanation?: string;
    improvement_suggestions?: string[];
    education_assessment?: string;
    language_assessment?: string;
    education_evidence?: string[];
    language_evidence?: string[];
    job_requirement_evidence?: string[];
  };
  if (!response.ok) throw new Error(body.detail ?? "履歷分析失敗");
  return {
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
  };
}
