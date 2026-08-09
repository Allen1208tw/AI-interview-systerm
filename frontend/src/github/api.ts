export type GitHubInstallation = {
  id: number;
  account_login: string;
  repositories: GitHubRepository[];
};

export type GitHubRepository = {
  id: number;
  repository: string;
  visibility: "public" | "private";
  default_branch: string;
};

type ErrorResponse = { detail?: string };

async function responseBody(response: Response): Promise<ErrorResponse> {
  return response.json() as Promise<ErrorResponse>;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { credentials: "include", ...init });
  if (!response.ok) {
    const body = await responseBody(response);
    throw new Error(body.detail ?? "GitHub 連結操作失敗，請稍後再試。");
  }
  return response.json() as Promise<T>;
}

export async function beginGitHubInstallation(): Promise<{ installation_url: string }> {
  return request("/api/v1/github/installations/authorize", { method: "POST" });
}

export async function completeGitHubInstallation(state: string, installationId: number): Promise<GitHubInstallation> {
  return request("/api/v1/github/installations/callback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ state, installation_id: installationId }),
  });
}

export async function listGitHubInstallations(): Promise<GitHubInstallation[]> {
  return request("/api/v1/github/installations");
}

export async function listGitHubRepositories(): Promise<GitHubRepository[]> {
  return request("/api/v1/github/repositories");
}

export async function removeGitHubRepository(repositoryId: number): Promise<void> {
  const response = await fetch(`/api/v1/github/repositories/${repositoryId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!response.ok) {
    const body = await responseBody(response);
    throw new Error(body.detail ?? "無法移除 repository。");
  }
}

export async function disconnectGitHubInstallation(
  installationId: number,
  deleteResults: boolean,
): Promise<void> {
  const response = await fetch(
    `/api/v1/github/installations/${installationId}?delete_results=${deleteResults}`,
    { method: "DELETE", credentials: "include" },
  );
  if (!response.ok) {
    const body = await responseBody(response);
    throw new Error(body.detail ?? "無法解除 GitHub App 連結。");
  }
}
