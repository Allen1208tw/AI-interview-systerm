export type Account = {
  email: string;
  role: "owner" | "member";
  status: "active" | "suspended";
};

type ApiError = { detail?: string };

function errorMessage(detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;

  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item) =>
      typeof item === "object" && item !== null && typeof item.msg === "string"
        ? [item.msg]
        : [],
    );
    if (messages.length > 0) return messages.join("\n");
  }

  return "請確認輸入內容後再試一次";
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  const body = (await response.json().catch(() => ({}))) as T & ApiError;
  if (!response.ok) {
    if (typeof body.detail !== "string") body.detail = errorMessage(body.detail);
    throw new Error(body.detail ?? "操作失敗，請稍後再試");
  }
  return body;
}
