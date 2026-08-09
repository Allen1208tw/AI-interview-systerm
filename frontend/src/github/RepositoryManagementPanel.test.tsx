import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { RepositoryManagementPanel, type RepositorySelection } from "./RepositoryManagementPanel";

const installation = {
  id: 4,
  account_login: "octocat",
  repositories: [{ id: 12, repository: "octocat/resume-api", visibility: "private", default_branch: "main" }],
};
const repository = installation.repositories[0];

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState({}, "", "/");
});

test("opens GitHub authorisation in a separate window", async () => {
  const user = userEvent.setup();
  const popup = {} as Window;
  const open = vi.spyOn(window, "open").mockReturnValue(popup);
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse({ installation_url: "https://github.com/apps/example/installations/new" })));

  render(<RepositoryManagementPanel />);
  await user.click(await screen.findByRole("button", { name: /GitHub App/ }));

  expect(open).toHaveBeenCalledWith(
    "https://github.com/apps/example/installations/new",
    "github-app-installation",
    expect.stringContaining("popup=yes"),
  );
  expect(await screen.findByText(/新視窗開啟/)).toBeInTheDocument();
});

test("completes the GitHub App callback returned to the frontend", async () => {
  window.history.replaceState({}, "", "/?state=test-state-12345678901234567890123456789012&installation_id=44");
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse(installation, 201))
    .mockResolvedValueOnce(jsonResponse([installation]))
    .mockResolvedValueOnce(jsonResponse([repository]));
  vi.stubGlobal("fetch", fetchMock);

  render(<RepositoryManagementPanel />);

  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/github/installations/callback",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ state: "test-state-12345678901234567890123456789012", installation_id: 44 }),
      }),
    );
  });
  expect(await screen.findByText("octocat/resume-api")).toBeInTheDocument();
});

test("only renders repositories returned by the authorised GitHub App installation", async () => {
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(jsonResponse([installation]))
    .mockResolvedValueOnce(jsonResponse([repository])));

  render(<RepositoryManagementPanel />);

  expect(await screen.findByText("octocat/resume-api")).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: /octocat\/resume-api/ })).toHaveAccessibleName(/私有/);
  expect(screen.getByText(/原始碼不會離開系統，也不會保存/)).toBeInTheDocument();
});

test("emits a safe repository selection with branch, commit, and relative paths", async () => {
  const user = userEvent.setup();
  const selections: RepositorySelection[][] = [];
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(jsonResponse([installation]))
    .mockResolvedValueOnce(jsonResponse([repository])));

  render(<RepositoryManagementPanel onRepositorySelectionsChange={(value) => selections.push(value)} />);
  await screen.findByText("octocat/resume-api");
  await user.click(screen.getByRole("checkbox", { name: /octocat\/resume-api/ }));
  await user.clear(screen.getByLabelText("分支"));
  await user.type(screen.getByLabelText("分支"), "feature/matching");
  await user.type(screen.getByLabelText("特定 commit（選填，優先於分支）"), "a1b2c3d");
  fireEvent.change(screen.getByLabelText("額外納入的目錄或檔案（每行一項，選填）"), {
    target: { value: "src/\n../secret\nconfig" },
  });

  expect(selections.at(-1)).toEqual([{
    repositoryId: 12,
    repository: "octocat/resume-api",
    visibility: "private",
    branch: "feature/matching",
    commit: "a1b2c3d",
    paths: ["src", "config"],
  }]);
});

test("disconnect sends the selected result retention choice", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse([installation]))
    .mockResolvedValueOnce(jsonResponse([repository]))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse([]));
  vi.stubGlobal("fetch", fetchMock);

  render(<RepositoryManagementPanel />);
  await screen.findByText("octocat");
  await user.click(screen.getByRole("radio", { name: "刪除使用這些 repository 的既有匹配結果" }));
  await user.click(screen.getByRole("button", { name: "解除 GitHub App 連結" }));

  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/github/installations/4?delete_results=true",
    expect.objectContaining({ method: "DELETE", credentials: "include" }),
  );
  expect(await screen.findByText("GitHub App 已解除連結。", { exact: true })).toBeInTheDocument();
});
