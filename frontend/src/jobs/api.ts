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
