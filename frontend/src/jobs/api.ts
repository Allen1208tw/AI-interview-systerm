export type JobListing = {
  source: string;
  external_id: string;
  title: string;
  company: string;
  location: string;
  summary: string;
  url: string;
};

export async function searchJobs(keyword: string): Promise<JobListing[]> {
  const response = await fetch("/api/v1/jobs/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ keyword }),
  });
  const body = (await response.json()) as { detail?: string; results?: JobListing[] };
  if (!response.ok) throw new Error(body.detail ?? "職缺搜尋失敗");
  return body.results ?? [];
}
