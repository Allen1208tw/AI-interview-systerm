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

test("creates and displays an immutable web report without another analysis request", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([{ id: 3, version: 1, total_score: "80.00", python_core_score: "28.00", required_technology_score: "32.00", practical_experience_score: "20.00", conclusion: "符合", summary: "分析摘要", github_disconnected: false, partial_analysis: false, excluded_repositories: [], created_at: "2026-08-10" }]))
    .mockResolvedValueOnce(response({ id: 9, match_result_id: 3, interview_session_id: null, rule_version: "goal-10-v1", created_at: "2026-08-10T00:00:00", snapshot: { sources: { resume: { version: 2, content_hash: "hash" }, job: { version: 1, title: "Python 後端工程師" }, github_repositories: [{ repository: "octo/portfolio", visibility: "private", branch: "main", commit: "abc" }] }, analysis: { scores: { total: "80.00", python_core: "28.00", required_technology: "32.00", practical_experience: "20.00" }, conclusion: "符合", summary: "固定摘要", suggestions: ["補強測試"], critical_requirements: [{ requirement: "FastAPI", status: 100, job_excerpt: "" }] }, interview: null, limitations: ["不重新呼叫 AI"] } }));
  vi.stubGlobal("fetch", fetchMock);

  render(<MatchAnalysisPanel selectedJobId={null} repositories={[]} />);
  await user.click(await screen.findByRole("button", { name: "建立固定報告" }));
  expect(await screen.findByRole("heading", { name: "分析報告" })).toBeInTheDocument();
  expect(screen.getByText(/固定摘要/)).toBeInTheDocument();
  expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/reports", expect.objectContaining({ method: "POST" }));
});

test("exports the saved report as a PDF without starting another analysis", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([{ id: 3, version: 1, total_score: "80.00", python_core_score: "28.00", required_technology_score: "32.00", practical_experience_score: "20.00", conclusion: "符合", summary: "固定摘要", github_disconnected: false, partial_analysis: false, excluded_repositories: [], created_at: "2026-08-10" }]))
    .mockResolvedValueOnce(response({ id: 9, match_result_id: 3, interview_session_id: null, rule_version: "goal-10-v1", created_at: "2026-08-10T00:00:00", snapshot: { sources: { resume: { version: 2, content_hash: "hash" }, job: { version: 1, title: "Python 工程師" }, github_repositories: [] }, analysis: { scores: { total: "80.00", python_core: "28.00", required_technology: "32.00", practical_experience: "20.00" }, conclusion: "符合", summary: "固定摘要", suggestions: [], critical_requirements: [] }, interview: null, limitations: [] } }))
    .mockResolvedValueOnce(new Response(new Blob(["%PDF-test"]), { status: 200, headers: { "Content-Type": "application/pdf" } }));
  vi.stubGlobal("fetch", fetchMock);
  const createObjectURL = vi.fn(() => "blob:report");
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });

  render(<MatchAnalysisPanel selectedJobId={null} repositories={[]} />);
  await user.click(await screen.findByRole("button", { name: "建立固定報告" }));
  await user.click(await screen.findByRole("button", { name: "下載繁體中文 PDF" }));

  expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/reports/9/pdf", { credentials: "include" });
  expect(createObjectURL).toHaveBeenCalledOnce();
});

test("compares a saved report with only its immediately prior report", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([]))
    .mockResolvedValueOnce(response([{ id: 3, version: 1, total_score: "90.00", python_core_score: "30.00", required_technology_score: "35.00", practical_experience_score: "25.00", conclusion: "符合", summary: "最新結果", github_disconnected: false, partial_analysis: false, excluded_repositories: [], created_at: "2026-08-10" }]))
    .mockResolvedValueOnce(response({ id: 9, match_result_id: 3, interview_session_id: null, rule_version: "goal-10-v1", created_at: "2026-08-10T00:00:00", snapshot: { sources: { resume: { version: 2, content_hash: "hash" }, job: { version: 1, title: "Python 工程師" }, github_repositories: [] }, analysis: { scores: { total: "90.00", python_core: "30.00", required_technology: "35.00", practical_experience: "25.00" }, conclusion: "符合", summary: "最新結果", suggestions: [], critical_requirements: [], evidence: [] }, interview: null, limitations: [] } }))
    .mockResolvedValueOnce(response({ current: { id: 9, created_at: "2026-08-10T00:00:00", summary: { total_score: "90.00", conclusion: "符合" } }, previous: { id: 8, created_at: "2026-08-09T00:00:00", summary: { total_score: "80.00", conclusion: "符合" } }, source_pair: { resume_version_id: 1, job_version_id: 2 }, changes: { scores: { total: { previous: "80.00", current: "90.00", delta: 10 } }, critical_requirements: [{ name: "FastAPI", previous: 50, current: 100 }], evidence: [{ name: "專案 API", previous: 50, current: 100 }], interview: { coverage: { previous: 60, current: 80, delta: 20 }, answer_depth: { previous: 70, current: 85, delta: 15 } } } }));
  vi.stubGlobal("fetch", fetchMock);

  render(<MatchAnalysisPanel selectedJobId={null} repositories={[]} />);
  await user.click(await screen.findByRole("button", { name: "建立固定報告" }));
  await user.click(await screen.findByRole("button", { name: "與前一版比較" }));

  expect(await screen.findByRole("heading", { name: "最新與前一版比較" })).toBeInTheDocument();
  expect(screen.getByText(/FastAPI：部分／相鄰證據 → 直接證據/)).toBeInTheDocument();
  expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/reports/9/comparison", expect.any(Object));
});
