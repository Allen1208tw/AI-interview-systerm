export type Interview = {
  id: number;
  status: "active" | "paused" | "completed" | "expired" | "processing_failed";
  duration_minutes: number;
  remaining_seconds: number;
  coverage_target: number;
  coverage: number;
  interview_readiness: number;
  composite_score: number;
  current_question: string | null;
  failure_message?: string;
  source_snapshot: {
    job_title: string;
    repositories: Array<{ repository: string; branch: string; commit: string }>;
    critical_thresholds?: Array<{ capability: string; minimum_score: number }>;
    coding_task?: { id: string; title: string; focus: string; prompt: string; starter_code: string };
    coding_stage?: "active" | "completed";
    coding_result?: { status: string; test_summary?: { passed: number; total: number } | null; completed_at: string };
  };
  unevaluated_capabilities: string[];
  critical_threshold_met: boolean;
  grade: string;
  evidence_cards: Array<{ capability: string; question: string; answer_excerpt: string; score: number; rationale: string; confidence: string }>;
};

async function request(path: string, method: string, body?: object): Promise<Interview> {
  const response = await fetch(path, { method, credentials: "include", headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const data = (await response.json()) as Interview & { detail?: string };
  if (!response.ok) throw new Error(data.detail ?? "面試操作失敗");
  return data;
}

export function startInterview(
  selectedJobId: number,
  resumeVersionId: number,
  durationMinutes: number,
  repositories: string[],
) {
  return request("/api/v1/interviews", "POST", {
    selected_job_id: selectedJobId,
    resume_version_id: resumeVersionId,
    duration_minutes: durationMinutes,
    repositories,
  });
}
export function getInterview(id: number) { return request(`/api/v1/interviews/${id}`, "GET"); }
export function answerInterview(id: number, answer: string) { return request(`/api/v1/interviews/${id}/answers`, "POST", { answer }); }
export function transitionInterview(id: number, action: "pause" | "resume" | "finish" | "retry") { return request(`/api/v1/interviews/${id}/${action}`, "POST"); }
export function completeCodingTask(
  id: number,
  taskId: string,
  result: { status: string; test_summary?: { passed: number; total: number } },
) {
  return request(`/api/v1/interviews/${id}/coding-result`, "POST", {
    task_id: taskId,
    status: result.status,
    ...(result.test_summary ? { test_summary: result.test_summary } : {}),
  });
}
