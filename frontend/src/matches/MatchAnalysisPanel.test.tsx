import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { MatchAnalysisPanel } from "./MatchAnalysisPanel";

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const resume = { id: 1, kind: "resume", version: 2, confirmed: true };
const jobVersion = { id: 2, kind: "job", version: 1, confirmed: true };

afterEach(() => vi.unstubAllGlobals());

test("embeds the selected-job analysis flow and carries selected GitHub repositories", async () => {
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(response([resume]))
    .mockResolvedValueOnce(response([jobVersion]))
    .mockResolvedValueOnce(response([])));

  render(<MatchAnalysisPanel
    embedded
    selectedJobId={5}
    repositories={[{ repositoryId: 1, repository: "octocat/portfolio", visibility: "public", branch: "main", commit: "abc", paths: [] }]}
  />);

  expect(await screen.findByRole("heading", { name: "開始分析" })).toBeInTheDocument();
  expect(screen.getByText("已選 1 個 GitHub repository 作為作品證據。")).toBeInTheDocument();
});

test("starts the complete preflight when the selected-job analysis action is requested", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(response([resume]))
    .mockResolvedValueOnce(response([jobVersion]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response({ id: 9 }))
    .mockResolvedValueOnce(response({ support_status: "supported", reason: null, requirements: [{ requirement: "FastAPI" }], critical_thresholds: [{ requirement: "兩年以上經驗" }] }))
    .mockResolvedValueOnce(response({ min_seconds: 60, max_seconds: 180 }));
  vi.stubGlobal("fetch", fetchMock);

  render(<MatchAnalysisPanel autoStartToken={1} selectedJobId={5} repositories={[]} />);

  expect(await screen.findByText("FastAPI")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/matches/scopes/9/preflight",
    expect.objectContaining({ method: "POST" }),
  );
});

test("blocks formal analysis for an unsupported preflight", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(response([resume]))
    .mockResolvedValueOnce(response([jobVersion]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response({ id: 9 }))
    .mockResolvedValueOnce(response({ support_status: "unsupported", reason: "此職缺不是 Python 軟體工程師。", requirements: [], critical_thresholds: [] })));

  render(<MatchAnalysisPanel selectedJobId={5} repositories={[]} />);
  await screen.findByRole("option", { name: "第 2 版" });
  await user.selectOptions(screen.getByLabelText("履歷版本"), "1");
  await user.selectOptions(screen.getByLabelText("職缺文件版本"), "2");
  await user.click(screen.getByRole("button", { name: "預檢職缺並取得預估時間" }));

  expect(await screen.findByText("無法開始正式分析")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "開始分析" })).not.toBeInTheDocument();
});

test("confirms estimate before queueing a supported analysis without GitHub", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(response([resume]))
    .mockResolvedValueOnce(response([jobVersion]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response({ id: 9 }))
    .mockResolvedValueOnce(response({ support_status: "supported", reason: null, requirements: [{ requirement: "FastAPI" }], critical_thresholds: [{ requirement: "兩年以上 Python 經驗" }] }))
    .mockResolvedValueOnce(response({ min_seconds: 60, max_seconds: 180 }))
    .mockResolvedValueOnce(response({ id: 12, status: "queued", stage: "repository_reading", estimated_min_seconds: 60, estimated_max_seconds: 180, partial_analysis: false, excluded_repositories: [], failed_repository: null, failure_message: null }));
  vi.stubGlobal("fetch", fetchMock);

  render(<MatchAnalysisPanel selectedJobId={5} repositories={[]} />);
  await screen.findByRole("option", { name: "第 2 版" });
  await user.selectOptions(screen.getByLabelText("履歷版本"), "1");
  await user.selectOptions(screen.getByLabelText("職缺文件版本"), "2");
  await user.click(screen.getByRole("button", { name: "預檢職缺並取得預估時間" }));
  expect(await screen.findByText(/預估時間：約 1–3 分鐘/)).toBeInTheDocument();
  expect(screen.getByText("FastAPI")).toBeInTheDocument();
  expect(screen.getByText("兩年以上 Python 經驗")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "開始分析" }));
  expect(await screen.findByText("分析進度")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/matches/scopes/9/analysis-jobs", expect.objectContaining({ method: "POST" }));
});

test("shows only latest and prior result, and keeps private code out of evidence", async () => {
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([
      { id: 3, version: 3, total_score: "80.00", python_core_score: "28.00", required_technology_score: "32.00", practical_experience_score: "20.00", conclusion: "符合", summary: "最新摘要", github_disconnected: true, partial_analysis: true, excluded_repositories: ["octo/old"], created_at: "2026-01-01" },
      { id: 2, version: 2, total_score: "75.00", python_core_score: "25.00", required_technology_score: "30.00", practical_experience_score: "20.00", conclusion: "符合", summary: "前一摘要", github_disconnected: false, partial_analysis: false, excluded_repositories: [], created_at: "2025-12-01" },
      { id: 1, version: 1, total_score: "50.00", python_core_score: "15.00", required_technology_score: "20.00", practical_experience_score: "15.00", conclusion: "不符合", summary: "不應顯示", github_disconnected: false, partial_analysis: false, excluded_repositories: [], created_at: "2025-11-01" },
    ])));
  render(<MatchAnalysisPanel selectedJobId={null} repositories={[]} />);
  expect(await screen.findByText(/最新結果/)).toBeInTheDocument();
  expect(screen.getByText(/前一版本/)).toBeInTheDocument();
  expect(screen.queryByText("不應顯示")).not.toBeInTheDocument();
  expect(screen.getByText(/GitHub 已解除連結/)).toBeInTheDocument();
  expect(screen.getByText(/部分分析，已排除：octo\/old/)).toBeInTheDocument();
});
