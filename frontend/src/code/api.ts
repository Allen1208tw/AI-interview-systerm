export type CodeExecution = {
  status: "completed" | "syntax_error" | "exception" | "time_limit" | "test_failed" | "output_limit" | "resource_limit";
  stdout: string;
  stderr: string;
  reason?: string;
  test_summary?: { passed: number; total: number };
  test_cases?: Array<{ name: string; kind: "public" | "hidden" | "edge"; passed: boolean; error?: string }>;
};

export async function runCode(source: string, taskId?: string): Promise<CodeExecution> {
  const response = await fetch("/api/v1/code-executions", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, task_id: taskId }),
  });
  const data = (await response.json()) as CodeExecution & { detail?: string };
  if (!response.ok) throw new Error(data.detail ?? "程式執行失敗。請再試一次。");
  return data;
}
