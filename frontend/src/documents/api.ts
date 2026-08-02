export type DocumentKind = "resume" | "job";

export type DocumentVersion = {
  id: number;
  kind: DocumentKind;
  version: number;
  content_hash: string;
  parsed_text: string;
  parsed_structure?: { skills?: string[]; sections?: string[] };
  confidence: number;
  needs_review: boolean;
  confirmed: boolean;
  created_at: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  const body = (await response.json().catch(() => ({}))) as T & { detail?: string };
  if (!response.ok) throw new Error(body.detail ?? "文件操作失敗");
  return body;
}

export function listVersions(kind: DocumentKind) {
  return request<DocumentVersion[]>(`/api/v1/documents/${kind}/versions`);
}

export function createVersion(payload: {
  kind: DocumentKind;
  source_type: "text" | "pdf" | "docx";
  raw_text?: string;
  content_base64?: string;
  filename?: string;
}) {
  return request<DocumentVersion>("/api/v1/documents/versions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function confirmVersion(id: number) {
  return request<DocumentVersion>(`/api/v1/documents/versions/${id}/confirm`, { method: "POST" });
}

export function deleteVersion(id: number) {
  return request<void>(`/api/v1/documents/versions/${id}`, { method: "DELETE" });
}

export function reparseVersion(id: number) {
  return request<DocumentVersion>(`/api/v1/documents/versions/${id}/reparse`, { method: "POST" });
}
