import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { JobsPanel } from "./JobsPanel";
import { loadJobDetails, searchJobs } from "./api";

vi.mock("../documents/api", () => ({
  listVersions: vi.fn().mockResolvedValue([]),
}));

vi.mock("./api", () => ({
  analyseJob: vi.fn(),
  importJob: vi.fn(),
  loadJobDetails: vi.fn(),
  searchJobs: vi.fn(),
  selectJob: vi.fn(),
}));

const pythonJob = {
  source: "1111", external_id: "python", title: "Python Engineer", company: "Example",
  location: "Taipei", experience: "", salary: "", summary: "", url: "https://example.test/python",
};
const dataJob = {
  source: "1111", external_id: "data", title: "Data Engineer", company: "Another",
  location: "Taichung", experience: "", salary: "", summary: "", url: "https://example.test/data",
};

describe("JobsPanel Goal 6 local filtering", () => {
  beforeEach(() => {
    vi.mocked(searchJobs).mockResolvedValue({
      results: [pythonJob, dataJob], source_status: { "1111": "ok" },
    });
    vi.mocked(loadJobDetails).mockResolvedValue([pythonJob, dataJob]);
  });

  it("filters already-loaded results without issuing a second search", async () => {
    render(<JobsPanel />);

    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "engineer" } });
    fireEvent.click(screen.getByRole("button", { name: /搜尋職缺/ }));
    expect(await screen.findByText("Python Engineer")).toBeInTheDocument();
    expect(screen.getByText("Data Engineer")).toBeInTheDocument();

    fireEvent.change(screen.getAllByRole("textbox")[1], { target: { value: "another" } });

    await waitFor(() => expect(screen.queryByText("Python Engineer")).not.toBeInTheDocument());
    expect(screen.getByText("Data Engineer")).toBeInTheDocument();
    expect(searchJobs).toHaveBeenCalledTimes(1);
  });

  it("explains the supported role scope when search finds no eligible jobs", async () => {
    vi.mocked(searchJobs).mockResolvedValueOnce({
      results: [], source_status: { "1111": "partially_blocked" },
      information_issues: [{
        code: "job_source_blocked",
        severity: "unknown",
        status: "unknown",
        message: "1111：部分頁面受驗證機制阻擋，結果可能不完整。",
        impact: "目前無法確認搜尋結果是否完整。",
        source: "1111",
        remedy: "請調整關鍵字或工作地點後重試；也可手動匯入，貼上標題、原始連結與完整內容。",
        evidence: [],
      }],
    });
    render(<JobsPanel />);

    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "Python" } });
    fireEvent.click(screen.getByRole("button", { name: /搜尋職缺/ }));

    const issues = await screen.findByRole("region", { name: "資料完整度與下一步" });
    expect(within(issues).getByText(/部分頁面受驗證機制阻擋/)).toBeInTheDocument();
    expect(within(issues).getByText(/來源：1111/)).toBeInTheDocument();
    expect(within(issues).getByText(/貼上標題、原始連結與完整內容/)).toBeInTheDocument();
    expect(screen.getByText(/Python／AI 工程職類/)).toBeInTheDocument();
  });
});
